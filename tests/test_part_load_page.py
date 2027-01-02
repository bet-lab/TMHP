"""``docs/source/validation/part-load.rst`` quotes the numbers the model produces.

The page's figures come from ``scripts/validation/part_load_figure.py``, which
writes what it plots to ``validation/data/part_load_figure/`` with a provenance
record. Two links are checked here, the same chain the parity pages have:

* prose -> CSV: every figure the page quotes is recomputed from the committed
  CSVs, or from the data files of the page's charts, and looked for in the
  sentence that states it. The charts' files are held to the same CSVs;
* CSV -> code: the committed CSVs are rerun in full (the fixed-temperature
  sweep, 144 points from the speed floor to the top speed, its 48-point
  entering-water twin and the four EN 14825 points, a few seconds) and must
  match at ``rel=1e-6``.

The first chart (``part-load.json``) draws five outdoor temperatures and four
water temperatures; four of its curves are conditions of the committed sweeps. The
air-to-air chart draws ``validation/data/ashp_part_load_sweep.csv``; the rerun of
that file against the model is a sample, in
``tests/test_study_results_current.py::test_ashp_trend_sample_reproduces``.

Before this the page had neither link, and its −7/45 °C sentence kept describing
the frost-free model ("flat", COP 2.73) after frost and defrost became the
default and the curve rose by 17 % (#154).
"""

from __future__ import annotations

import inspect
import io
import json
import math
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tmhp import OperatingLimitWarning

from ._expected_warnings import ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF)

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE = REPO_ROOT / "docs" / "source" / "validation" / "part-load.rst"
DATA = REPO_ROOT / "validation" / "data" / "part_load_figure"
KEYMARK = REPO_ROOT / "validation" / "data" / "keymark_en14825_summary.csv"
ASHP_SWEEP = REPO_ROOT / "validation" / "data" / "ashp_part_load_sweep.csv"
NAMEPLATE_W = 9000.0

HINT = "모델 동작이 바뀌었다. python -m scripts.validation.part_load_figure 로 다시 만들고 part-load.rst 를 고쳐라"


def _flat(text: str) -> str:
    """Whitespace-collapsed text with ASCII minus, so line wraps and U+2212 do not matter."""
    return re.sub(r"\s+", " ", text).replace("−", "-")


def _section(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i : text.index(end, i)]


def _chart(name: str) -> dict:
    """The data file of a chart of the page."""
    return json.loads((REPO_ROOT / f"docs/source/_static/data/figures/{name}.json").read_text(encoding="utf-8"))


def _curves(name: str) -> dict[tuple[str, str], dict]:
    """The curves of a chart over the share of the maximum heat, by their first switch and outdoor temperature."""
    chart = _chart(name)
    options = chart["choices"][0]["options"]
    return {
        (options[s["when"][0]], s["name"].replace("−", "-")): s
        for s in chart["series"]
        if s.get("draw") != "dots" and s["when"][1] == 0
    }


@pytest.fixture(scope="module")
def page() -> str:
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def sweep() -> pd.DataFrame:
    return pd.read_csv(DATA / "sweep.csv")


@pytest.fixture(scope="module")
def trajectory() -> pd.DataFrame:
    return pd.read_csv(DATA / "trajectory.csv").set_index("point")


@pytest.fixture(scope="module")
def band() -> pd.DataFrame:
    keymark = pd.read_csv(KEYMARK)
    return keymark[keymark.application == "low"].set_index("point")


def _curve(sweep: pd.DataFrame, t_outdoor: float, lwt: float) -> dict:
    """One sweep curve: its capacity range, the COP at the top speed, the nameplate and the floor, and its shape.

    ``running`` is the COP of the rows above the floor in drawing order (top speed first); ``below`` the
    ``Q_min [W]`` the requests below the floor name -- they are the unit off (``compressor_min_speed``), and the
    floor row is the machine solved at that duty.
    """
    rows = sweep[(sweep.t_outdoor_C == t_outdoor) & (sweep.lwt_C == lwt)]
    assert rows.failure_reason.isin(["none", "compressor_min_speed"]).all(), f"{t_outdoor}/{lwt}: a point failed"
    off = rows[rows.failure_reason == "compressor_min_speed"]
    rows = rows[rows.failure_reason == "none"]
    q_max = float(rows.q_max_W.iloc[0])
    assert (rows.q_max_W == q_max).all()
    nameplate = rows[rows.is_nameplate]
    assert len(nameplate) == 1 and nameplate.plr.iloc[0] == 1.0 and nameplate.q_request_W.iloc[0] == NAMEPLATE_W
    nameplate = nameplate.iloc[0]
    floor = rows[rows.at_floor]
    assert len(floor) == 1 and len(off) >= 2
    low = floor.iloc[0]
    # Every request the unit is off for lies below the floor it names, and the floor row runs just above it.
    assert (off.q_request_W < off.q_min_W).all()
    assert low.q_request_W >= off.q_min_W.max() * (1.0 - 1e-3)
    top = rows.loc[rows.delivered_fraction_of_max.idxmax()]
    # The maximum is the top speed's at each of these conditions: the discharge gas is below its limit there.
    assert top.delivered_fraction_of_max == pytest.approx(1.0, rel=1e-3) and top.rps == pytest.approx(120.0)
    near_75 = rows.loc[(rows.plr - 0.75).abs().idxmin()]
    running = rows[~rows.at_floor].sort_values("delivered_fraction_of_max", ascending=False)
    peak = rows.loc[rows.cop.idxmax()]
    inside = rows[~rows.efficiency_extrapolated]
    return {
        "q_max": q_max,
        "q_min": float(low.q_delivered_W),
        "q_floor_request": float(low.q_request_W),
        "nameplate_of_max_pct": NAMEPLATE_W / q_max * 100.0,
        "floor_of_nameplate_pct": float(low.q_delivered_W) / NAMEPLATE_W * 100.0,
        "top": float(top.cop),
        "top_rps": float(top.rps),
        "at_nameplate": float(nameplate.cop),
        "nameplate_rps": float(nameplate.rps),
        "at_75": float(near_75.cop),
        "plr_75": float(near_75.plr),
        "floor": float(low.cop),
        "top_to_floor_pct": (float(low.cop) / float(top.cop) - 1.0) * 100.0,
        "top_to_nameplate_pct": (float(nameplate.cop) / float(top.cop) - 1.0) * 100.0,
        "gain_pct": (float(low.cop) / float(nameplate.cop) - 1.0) * 100.0,  # nameplate duty -> speed floor
        "running": running.cop.to_numpy(),
        "peak": float(peak.cop),
        "peak_q": float(peak.q_delivered_W),
        "below": off.q_min_W.to_numpy(),
        "inside_min_pct": float(inside.delivered_fraction_of_max.min()) * 100.0,
        "inside_max_pct": float(inside.delivered_fraction_of_max.max()) * 100.0,
        "inside_least": float(inside.cop[inside.delivered_fraction_of_max.idxmin()]),
        "top_extrapolated": bool(top.efficiency_extrapolated),
        "floor_extrapolated": bool(low.efficiency_extrapolated),
    }


CONDITIONS = ((7.0, 35.0), (7.0, 45.0), (-7.0, 45.0))


# ---------------------------------------------------------------------------
# prose -> CSV
# ---------------------------------------------------------------------------
def test_sweep_columns_are_the_two_axes(sweep: pd.DataFrame) -> None:
    """``plr`` stays the request over the nameplate; the new columns are the request and the delivery over the maximum."""
    assert sweep.plr.to_numpy() == pytest.approx((sweep.q_request_W / NAMEPLATE_W).to_numpy())
    assert sweep.plr_max.to_numpy() == pytest.approx((sweep.q_request_W / sweep.q_max_W).to_numpy())
    assert sweep.delivered_fraction_of_max.to_numpy() == pytest.approx(
        (sweep.q_delivered_W / sweep.q_max_W).to_numpy(), nan_ok=True
    )
    for t_outdoor, lwt in CONDITIONS:
        rows = sweep[(sweep.t_outdoor_C == t_outdoor) & (sweep.lwt_C == lwt)]
        # Above the floor the machine delivers what is asked (to the floor's search tolerance,
        # tmhp._opt_utils.FLOOR_MATCH_RTOL), so the two maximum-based columns agree there.
        above = rows[(rows.failure_reason == "none") & (rows.capacity_clamped != "max")]
        assert above.q_delivered_W.to_numpy() == pytest.approx(above.q_request_W.to_numpy(), rel=2e-4)
        # The top row is the over-request answered at the top speed; every other request is at most the maximum.
        top = rows.iloc[0]
        assert top.q_request_W > top.q_max_W and top.capacity_clamped == "max"
        assert top.q_delivered_W == pytest.approx(top.q_max_W, rel=1e-9)
        assert rows.iloc[1:].q_request_W.max() <= 0.99 * rows.q_max_W.iloc[0] and rows.plr.max() > 1.0
        # Below the floor the unit is off: nothing delivered, the floor named.
        off = rows[rows.failure_reason == "compressor_min_speed"]
        assert len(off) and off.q_delivered_W.isna().all() and (off.q_min_W > off.q_request_W).all()


def test_the_chart_holds_the_committed_sweeps(sweep: pd.DataFrame) -> None:
    """Three curves of the first chart are conditions of ``sweep.csv`` and one of ``entering_water.csv``: every point
    they share is the same, and the ends and the dashed stretches are those of the study."""
    curves, chart = _curves("part-load"), _chart("part-load")
    studied = {
        (f"Leaving {lwt:.0f} °C", f"{t:.0f} °C"): sweep[(sweep.t_outdoor_C == t) & (sweep.lwt_C == lwt)]
        for t, lwt in CONDITIONS
    }
    studied["Entering 30 °C", "7 °C"] = pd.read_csv(DATA / "entering_water.csv")
    for key, rows in studied.items():
        rows = rows[rows.failure_reason == "none"]
        curve = curves[key]
        for x, y in zip(curve["x"], curve["y"], strict=True):
            near = rows.loc[(100 * rows.delivered_fraction_of_max - x).abs().idxmin()]
            assert 100 * near.delivered_fraction_of_max == pytest.approx(x, abs=0.06), f"{key} at {x} %. {HINT}"
            # The floor is found from the last request that runs, and the chart asks for fewer loads than the study.
            close = 3e-3 if near.at_floor else 6e-4
            assert near.cop == pytest.approx(y, abs=close), f"{key} at {x} %. {HINT}"
        inside = rows[~rows.efficiency_extrapolated].delivered_fraction_of_max * 100
        (low, first), (last, high) = curve["dashed"]
        assert (low, high) == (curve["x"][0], curve["x"][-1])
        assert [first, last] == pytest.approx([inside.min(), inside.max()], abs=2.1), key
    # The switch to the rated 9 kW draws the same points over another heat.
    options = chart["choices"][0]["options"]
    table = {(row[0], row[1].replace("−", "-")): row for row in chart["table"]["rows"]}
    for other in chart["series"]:
        if other.get("draw") == "dots" or other["when"][1] == 0:
            continue
        key = (options[other["when"][0]], other["name"].replace("−", "-"))
        assert other["y"] == curves[key]["y"]
        assert other["x"] == pytest.approx([x * table[key][3] / 9.0 for x in curves[key]["x"]], abs=0.2), key


def test_what_the_curves_show_quotes_the_chart(page: str) -> None:
    """The readings under the first chart: the peak, the flat range, the fall at small loads and the floor."""
    curves, text = _curves("part-load"), _flat(page)

    table = _chart("part-load")["table"]
    highest, place = (table["columns"].index(f"Highest COP{at}") for at in ("", " at [% of most heat]"))
    rows = {(row[0], row[1].replace("−", "-")): row for row in table["rows"]}

    def peak(water: str, outdoor: str) -> tuple[float, float]:
        """The highest COP of a curve and its load, as the chart's table has them."""
        key = (f"Leaving {water} °C", f"{outdoor} °C")
        cop, at = rows[key][highest], rows[key][place]
        near = min(zip(curves[key]["x"], curves[key]["y"], strict=True), key=lambda point: abs(point[0] - at))
        assert cop == max(curves[key]["y"]) == near[1]
        return cop, at

    main = curves["Leaving 45 °C", "7 °C"]
    (top, at), (_, cold_at), (_, coldest_at) = peak("45", "7"), peak("45", "-7"), peak("45", "-15")
    assert (
        f"With water leaving at 45 °C and 7 °C outside, COP is {main['y'][-1]:.2f} at the maximum heat and {top:.2f} "
        f"at {at:.0f} % of it."
    ) in text, HINT
    assert (
        f"COP is {main['y'][-1]:.2f} at the maximum heat, {top:.2f} at {at:.0f} % of it and {main['y'][0]:.2f} at the "
        f"smallest load, {main['x'][0]:.0f} % of the maximum."
    ) in text, HINT
    assert coldest_at > cold_at > at
    assert (
        f"In colder air the peak lies at a higher load: {cold_at:.0f} % of the maximum at -7 °C and {coldest_at:.0f} % at "
        "-15 °C"
    ) in text, HINT
    flat = [x for x, y in zip(main["x"], main["y"], strict=True) if y >= 0.95 * top]
    assert (
        f"COP stays within 5 % of its peak from {min(flat):.0f} to {max(flat):.0f} % of the maximum. The water "
        f"temperature matters more: the peak is {peak('35', '7')[0]:.2f} with water at 35 °C and "
        f"{peak('55', '7')[0]:.2f} at 55 °C"
    ) in text, HINT
    under = [100 * (1 - curve["y"][0] / max(curve["y"])) for curve in curves.values()]
    assert f"At the smallest load COP is {min(under):.0f} to {max(under):.0f} % under the peak of its curve." in text, (
        HINT
    )
    # The open point is the speed floor; the two curves without one end at the discharge limit (the test below).
    at_floor = [curve for curve in curves.values() if curve.get("open") == "start"]
    assert len(at_floor) == len(curves) - 2
    for curve in at_floor:
        end, inside = curve["y"][0], curve["y"][curve["x"].index(curve["dashed"][0][1])]
        assert (inside - end) / (max(curve["y"]) - end) > 0.5, curve["name"]
    assert (
        "On a curve that ends at the speed floor most of that fall lies below 30 rev/s, where the compressor maps"
        in text
    )
    floors = [curve["x"][0] for curve in at_floor]
    lost = [100 * (1 - curve["y"][0] / curve["y"][1]) for curve in at_floor]
    assert max(curve["x"][1] - curve["x"][0] for curve in at_floor) <= 3.1
    assert f"The smallest load is {min(floors):.0f} to {max(floors):.0f} % of the maximum." in text, HINT
    assert f"which costs up to {max(lost):.0f} % of the COP over the last few percent" in text, HINT


def test_the_discharge_limit_ends_the_curves_in_cold_air(page: str, sweep: pd.DataFrame, figure) -> None:
    """The maximum is the top speed's at the conditions of the sweep and the discharge limit's in cold air with hot
    water. There the limit ends the curve at small loads too, above the speed floor, and at -15/55 °C, the one condition
    the chart has no curve for, it refuses every duty."""
    curves, text = _curves("part-load"), _flat(page)
    for t, lwt in CONDITIONS:
        assert _curve(sweep, t, lwt)["top_rps"] == pytest.approx(120.0)
    table = {(row[0], row[1].replace("−", "-")): row for row in _chart("part-load")["table"]["rows"]}
    model = figure._model()
    top_rps, least_pct, least_rps = [], [], []
    for T0, water in ((-15.0, 45.0), (-7.0, 55.0)):
        key = (f"Leaving {water:.0f} °C", f"{T0:.0f} °C")
        top = figure.sweep_fixed_temperatures(((T0, water),), (0.5,))[0]
        assert top["capacity_clamped"] == "max" and top["rps"] < 119.0
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", OperatingLimitWarning)
            probe, _ = figure.solve_at_leaving_water(model, T0, water, figure.MAX_PROBE_W, figure.WATER_FLOW_KG_S)
        assert probe["capacity_binding"] == "discharge_temperature"
        q_min, q_max = 1000 * table[key][2], 1000 * table[key][3]
        assert q_max == pytest.approx(top["q_max_W"], abs=0.6), HINT
        # The end of the curve runs next to the limit and above the speed floor. Every smaller load is refused for the
        # gas, and no load between the two ends is refused: what runs is one stretch.
        end, _ = figure.solve_at_leaving_water(model, T0, water, q_min + 1.0, figure.WATER_FLOW_KG_S)
        assert end["failure_reason"] == "none" and 149.0 < end["T_ref_cmp_out [°C]"] <= 150.0
        assert end["cmp_rpm [rpm]"] / 60.0 > 1.3 * model.rps_min
        loads = {"discharge_temp_above_max": (0.3, 0.6, 0.9, 0.99), "none": (1.01, 1.2, 1.6, 2.0, 3.0, 4.0)}
        for reason, factors in loads.items():
            for factor in factors:
                row, _ = figure.solve_at_leaving_water(model, T0, water, factor * q_min, figure.WATER_FLOW_KG_S)
                assert row["failure_reason"] == reason, (T0, water, factor, HINT)
        assert "open" not in curves[key]
        top_rps.append(top["rps"])
        least_pct.append(curves[key]["x"][0])
        least_rps.append(end["cmp_rpm [rpm]"] / 60.0)
    assert {key for key, curve in curves.items() if "open" not in curve} == {
        ("Leaving 45 °C", "-15 °C"),
        ("Leaving 55 °C", "-7 °C"),
    }
    assert (
        "At -15 °C with water at 45 °C, and at -7 °C with water at 55 °C, the limit of the discharge gas ends the curve "
        f"on both sides. The maximum is reached at {top_rps[0]:.0f} and {top_rps[1]:.0f} rev/s, before the top speed."
    ) in text, HINT
    assert (
        f"the curves end at {least_pct[0]:.0f} and {least_pct[1]:.0f} % of the maximum, at {least_rps[0]:.0f} and "
        f"{least_rps[1]:.0f} rev/s, above the speed floor."
    ) in text, HINT
    assert (
        f"At -7/55 °C the discharge temperature reaches ``T_dis_max`` (150 °C for R32) at {top_rps[1]:.0f} rev/s, before "
        f"the top speed, and the maximum is {table['Leaving 55 °C', '-7 °C'][3]:.1f} kW."
    ) in text, HINT
    assert figure.NEXT_REQUEST == 1.02
    waters, outdoors = {water for water, _ in curves}, {outdoor for _, outdoor in curves}
    assert {(w, t) for w in waters for t in outdoors} - set(curves) == {("Leaving 55 °C", "-15 °C")}
    for duty in (1000.0, 1500.0, 2000.0, 3000.0, 4500.0, 6000.0, 9000.0):
        row, _ = figure.solve_at_leaving_water(model, -15.0, 55.0, duty, figure.WATER_FLOW_KG_S)
        assert row["failure_reason"] == "discharge_temp_above_max", (duty, HINT)
    assert "At -15 °C with water at 55 °C the gas is above its limit at every load" in text


def _shape(sweep: pd.DataFrame, t_outdoor: float, lwt: float) -> dict:
    """Where a curve peaks, from the top speed down to the floor point: the share of the maximum and the speed
    there, how far the peak is above the floor's COP, the steps down of more than 1e-4 on the way to it and the steps
    up after it, each with the share of the maximum it leads to."""
    rows = sweep[(sweep.t_outdoor_C == t_outdoor) & (sweep.lwt_C == lwt) & (sweep.failure_reason == "none")]
    running = rows[~rows.at_floor].sort_values("delivered_fraction_of_max", ascending=False)
    floor = rows[rows.at_floor]
    path = pd.concat([running, floor], ignore_index=True)  # top speed first, the floor row (the end) last
    cop = path.cop.to_numpy(float)
    steps = cop[1:] / cop[:-1] - 1.0
    peak = int(cop.argmax())
    return {
        "peak_is_floor": peak == len(cop) - 1,
        "peak_pct": float(path.delivered_fraction_of_max.iloc[peak]) * 100.0,
        "peak_rps": float(path.rps.iloc[peak]),
        "above_floor_pct": (cop[peak] / cop[-1] - 1.0) * 100.0,
        "dips": [
            (float(path.delivered_fraction_of_max.iloc[i + 1]) * 100.0, s)
            for i, s in enumerate(steps[:peak])
            if s < -1e-4
        ],
        "rises_after_peak": [
            (float(path.delivered_fraction_of_max.iloc[i + 1]) * 100.0, s)
            for i, s in enumerate(steps[peak:], start=peak)
            if s >= 0
        ],
    }


def test_every_curve_peaks_above_the_speed_floor_and_ends_on_it(figure, sweep: pd.DataFrame) -> None:
    """The end of each curve is the compressor at its lowest speed with the outdoor fan at or near its smallest
    airflow."""
    # The steps up below the peak. At 7/35 °C the best point between 44 and 48 % of the maximum has the coil at
    # 0.01 °C, where the water from the air begins to freeze: a narrow optimum that the search over the outdoor
    # approach finds at 48 % and misses at 47, 46 and 44 %, so the COP drops by 0.3 % there and recovers.
    rises = {(7.0, 35.0): [46.0, 44.0], (7.0, 45.0): [], (-7.0, 45.0): []}
    for t_outdoor, lwt in CONDITIONS:
        curve, shape = _curve(sweep, t_outdoor, lwt), _shape(sweep, t_outdoor, lwt)
        assert not shape["peak_is_floor"], (t_outdoor, lwt)
        assert [round(at, 1) for at, _ in shape["rises_after_peak"]] == rises[t_outdoor, lwt], (t_outdoor, lwt)
        assert all(step < 1e-3 for _, step in shape["rises_after_peak"]), (t_outdoor, lwt)
        # The least duty a request below the end names moves with the entering water of that request.
        # The end is solved FLOOR_MARGIN above the duty the last of them names.
        assert curve["below"] == pytest.approx(curve["q_min"] / figure.FLOOR_MARGIN, rel=3e-3), (t_outdoor, lwt)
        model = figure._model()
        end, _ = figure.solve_at_leaving_water(model, t_outdoor, lwt, curve["q_floor_request"], figure.WATER_FLOW_KG_S)
        assert end["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=2e-3), (t_outdoor, lwt)
        fan = end["dV_ou_a [m3/s]"] / model.dV_fan_a_min
        if (t_outdoor, lwt) == (7.0, 45.0):
            # The coil comes to 0.01 °C first. Below it the water from the air freezes and gives the coil more heat,
            # which the smallest airflow cannot hold back: the curve ends just above, with the fan 6 % over it.
            assert 0.01 < end["T_ref_evap_sat [°C]"] < 0.05 and 1.05 < fan < 1.06
        else:
            assert fan <= 1.01, (t_outdoor, lwt)


def _smallest_approach_pct(figure, t_outdoor: float, lwt: float, fractions: tuple[float, ...]) -> tuple[float, float]:
    """The largest of the sweep's shares of the maximum at which the outdoor coil runs at the smallest approach the
    superheat admits [%], and that approach [K]; every smaller share given runs there too."""
    model = figure._model()
    least = model.dT_superheat + model.dT_hx_min
    q_max = figure.maximum_capacity(model, t_outdoor, lwt)
    held = {}
    for fraction in fractions:
        result, _ = figure.solve_at_leaving_water(model, t_outdoor, lwt, fraction * q_max, figure.WATER_FLOW_KG_S)
        assert result["failure_reason"] == "none", (fraction, result["failure_reason"])
        approach = result["T_ou_a_in [°C]"] - result["T_ref_evap_sat [°C]"]
        assert approach > least - 1e-6 and result["dT_ref_superheat [K]"] == model.dT_superheat, (fraction, approach)
        held[fraction] = approach < least + 1e-6
    share = max(fraction for fraction, at_least in held.items() if at_least)
    assert not all(held.values()) and all(at_least for fraction, at_least in held.items() if fraction <= share), held
    return share * 100.0, least


def test_the_peak_and_the_smallest_approach_of_the_outdoor_coil(page: str, figure, sweep: pd.DataFrame) -> None:
    """'As the load falls, the outdoor coil comes down to the smallest approach its superheat admits, 5.5 K
    (:ref:`fixed-superheat`). ... it holds this approach from 30 %, 34 % and 62 % of the maximum down. ... At 7 °C outside
    the peak lies above that load ... At -7 °C it lies below.'"""
    grid = tuple(k / 100.0 for k in (16, 20, 28, 30, 32, 34, 36, 54, 60, 62, 64))
    held = [_smallest_approach_pct(figure, t, lwt, grid) for t, lwt in CONDITIONS]
    peaks = [_shape(sweep, t, lwt)["peak_pct"] for t, lwt in CONDITIONS]
    assert peaks[0] > held[0][0] + 5.0 and peaks[1] > held[1][0] + 5.0 and peaks[2] < held[2][0] - 5.0, (peaks, held)
    text = _flat(page)
    assert (
        "As the load falls, the outdoor coil comes down to the smallest approach its superheat admits, "
        f"{held[0][1]:.1f} K (:ref:`fixed-superheat`). With 35 and 45 °C water at 7 °C and 45 °C water at -7 °C it holds "
        f"this approach from {held[0][0]:.0f} %, {held[1][0]:.0f} % and {held[2][0]:.0f} % of the maximum down."
    ) in text, (held, HINT)
    assert "At 7 °C outside the peak lies above that load" in text and "At -7 °C it lies below." in text


def test_the_turn_over_at_7_45_with_a_dry_coil(page: str, figure, monkeypatch: pytest.MonkeyPatch) -> None:
    """'With a dry coil (outdoor_wet_coil=False) the +7/45 °C curve comes to the smallest approach at 24 % of its
    maximum instead of 34 %, and rises at every step from COP 3.18 at the maximum to a peak of 3.81 at 46 % of it
    (46 rev/s), close to the 47 % of the wet coil. The wet coil adds 9.5 % at the top speed and 5.3 % at the peak.'"""
    sweep = pd.read_csv(DATA / "sweep.csv")
    wet, wet_peak_pct = _curve(sweep, 7.0, 45.0), _shape(sweep, 7.0, 45.0)["peak_pct"]
    grid = tuple(k / 100.0 for k in (20, 22, 24, 26, 32, 34, 36))
    wet_pct, _ = _smallest_approach_pct(figure, 7.0, 45.0, grid)
    monkeypatch.setattr(figure, "MODEL_SETTINGS", {**figure.MODEL_SETTINGS, "outdoor_wet_coil": False})
    dry_pct, _ = _smallest_approach_pct(figure, 7.0, 45.0, grid)
    dry_rows = pd.DataFrame(figure.sweep_fixed_temperatures(conditions=((7.0, 45.0),)))
    assert dry_rows.failure_reason.isin(["none", "compressor_min_speed"]).all()
    dry = _shape(dry_rows, 7.0, 45.0)
    # Up at every step to a peak below the wet coil's, above the smallest approach, and down from there.
    assert not dry["peak_is_floor"] and not dry["dips"] and not dry["rises_after_peak"]
    assert dry["peak_pct"] > dry_pct + 5.0
    dry_curve = _curve(dry_rows, 7.0, 45.0)
    assert (
        f"the +7/45 °C curve comes to the smallest approach at {dry_pct:.0f} % of its maximum instead of "
        f"{wet_pct:.0f} %, and rises at every step from COP {dry_curve['top']:.2f} at the maximum to a peak of "
        f"{dry_curve['peak']:.2f} at {dry['peak_pct']:.0f} % of it ({dry['peak_rps']:.0f} rev/s), close to the "
        f"{wet_peak_pct:.0f} % of the wet coil. The wet coil adds {(wet['top'] / dry_curve['top'] - 1) * 100:.1f} % at the "
        f"top speed and {(wet['peak'] / dry_curve['peak'] - 1) * 100:.1f} % at the peak"
    ) in _flat(page), HINT


def test_extrapolation_paragraph(page: str, sweep: pd.DataFrame) -> None:
    """'the flag ``efficiency_extrapolated`` is clear from 28–30 % to 92 % of the maximum'."""
    from tmhp.compressor_efficiency import DOMAIN

    curves = [_curve(sweep, t, lwt) for t, lwt in CONDITIONS]
    for curve in curves:
        assert curve["top_extrapolated"] and curve["floor_extrapolated"]
    lows = sorted(round(c["inside_min_pct"]) for c in curves)
    highs = sorted(round(c["inside_max_pct"]) for c in curves)
    low_text = f"{lows[0]}–{lows[-1]} %" if lows[0] != lows[-1] else f"{lows[0]} %"
    high_text = f"{highs[0]}–{highs[-1]} %" if highs[0] != highs[-1] else f"{highs[-1]} %"
    text = _flat(page)
    lo, hi = DOMAIN.rps_range
    assert f"runs from {lo:.0f} to {hi:.0f} rev/s, and with 35 or 45 °C water at 7 °C and 45 °C water at -7 °C" in text
    expected = f"the flag ``efficiency_extrapolated`` is clear from {low_text} to {high_text} of the maximum."
    assert expected in text, f"{expected!r}. {HINT}."
    w45 = curves[1]
    assert (
        f"at +7/45 °C COP is {w45['inside_least']:.2f} at the smallest load inside the data, "
        f"{(1 - w45['inside_least'] / w45['peak']) * 100:.0f} % under the peak, and {w45['floor']:.2f} at the end of the "
        f"curve, {(1 - w45['floor'] / w45['peak']) * 100:.0f} % under it"
    ) in text, HINT


def test_denominator_paragraph_quotes_the_nameplate_share(page: str, sweep: pd.DataFrame) -> None:
    w35, w45, cold = (_curve(sweep, t, lwt) for t, lwt in CONDITIONS)
    expected = (
        "At the three conditions 7 °C air with 35 °C water, 7/45 °C and -7/45 °C, 9 kW is "
        f"{w35['nameplate_of_max_pct']:.0f} %, {w45['nameplate_of_max_pct']:.0f} % and "
        f"{cold['nameplate_of_max_pct']:.0f} % of the maximum heat"
    )
    assert expected in _flat(page), f"{expected!r}. {HINT}."


def test_the_capacity_that_other_curves_divide_by_follows_the_outdoor_temperature(page: str) -> None:
    """The largest heat of the first chart's machine, leaving water of one temperature, in warm and in cold air.

    Neither condition is in the committed sweeps, so the model is asked, and the chart's table has its answers."""
    from scripts.validation.part_load_figure import sweep_fixed_temperatures

    quoted = re.search(
        r"with water leaving at (\d+) °C, the machine of the first chart has ([\d.]+) times the capacity at (\d+) °C "
        r"that it has at (-?\d+) °C\.",
        _flat(page),
    )
    assert quoted is not None
    water, ratio, warm, cold = quoted.groups()
    table = _chart("part-load")["table"]
    largest = {
        (row[0], row[1].replace("−", "-")): row[table["columns"].index("Most heat [kW]")] for row in table["rows"]
    }
    capacity = [
        sweep_fixed_temperatures(((float(air), float(water)),), (1.0,))[0]["q_max_W"] / 1e3 for air in (warm, cold)
    ]
    assert f"{capacity[0] / capacity[1]:.1f}" == ratio
    drawn = [largest[f"Leaving {water} °C", f"{air} °C"] for air in (warm, cold)]
    assert drawn == pytest.approx(capacity, abs=0.06)


def test_entering_water_paragraph_quotes_its_sweep(page: str, sweep: pd.DataFrame) -> None:
    """The same machine with the entering water held: its floor against the leaving-water curve."""
    rows = pd.read_csv(DATA / "entering_water.csv")
    assert rows.failure_reason.isin(["none", "compressor_min_speed"]).all(), "an entering-water sweep point failed"
    rows = rows[rows.failure_reason == "none"]
    nameplate = rows[rows.is_nameplate].iloc[0]
    held = _curve(sweep, 7.0, 35.0)
    # At the 9 kW duty the two sweeps are the same operating point (30 °C in, 35 °C out).
    assert nameplate.lwt_C == pytest.approx(35.0, abs=0.01) and nameplate.cop == pytest.approx(
        held["at_nameplate"], rel=1e-3
    )
    peak = rows.loc[rows.cop.idxmax()]
    floor = rows[rows.at_floor].iloc[0]
    # The curve peaks inside the maps' data, between its floor and the 9 kW duty, and higher than with the leaving
    # water held ("the curve rises further"). It falls to its floor row, below the COP at 9 kW.
    assert not peak.at_floor and not peak.efficiency_extrapolated and peak.q_delivered_W < nameplate.q_delivered_W
    assert peak.cop > held["peak"] and floor.cop < nameplate.cop < peak.cop
    assert (rows.t_water_in_C == 30.0).all()
    assert (
        f"at 7 °C air it peaks at COP {peak.cop:.2f} ({peak.q_delivered_W / 1000:.2f} kW, {peak.rps:.0f} rev/s), "
        f"{(peak.cop / nameplate.cop - 1) * 100:.1f} % above its value at 9 kW, and ends at {floor.cop:.2f}. The 9 kW "
        "point is the same in both cases, 7 °C air and water from 30 to 35 °C"
    ) in _flat(page), HINT


def test_decomposition_quotes_the_study(page: str) -> None:
    """What ASHPB gains from full load to its best load and loses to the speed floor with the default maps, and the
    range of the same change for ASHP over its pressure ratios at full load, from the committed decomposition. (Until #274 the study also froze the three
    efficiencies at their full-load values; a model takes no efficiencies of its own since then.)"""
    decomposition = pd.read_csv(REPO_ROOT / "validation" / "data" / "fixed_boundary_plr" / "decomposition.csv")

    def gain(variant: str, model_class: str, ref: str | None = None, t: float | None = None) -> list[tuple]:
        """Change from full load to the last load that runs [%], the pressure ratio at full load, the largest gain
        over full load [%] and the load of it [%]."""
        rows = decomposition[(decomposition.variant == variant) & (decomposition.model_class == model_class)]
        if ref is not None:
            rows = rows[(rows.refrigerant == ref) & (rows.t_outdoor_C == t)]
        out = []
        for _, case in rows[rows.failure_reason == "none"].groupby(["refrigerant", "t_outdoor_C", "t_sink_C"]):
            case = case.sort_values("plr_request", ascending=False)
            running = case[case.capacity_clamped.isna()]
            full, best = case.cop_sys.iloc[0], case.loc[case.cop_sys.idxmax()]
            change = (running.cop_sys.iloc[-1] / full - 1.0) * 100.0
            out.append((change, case.pr.iloc[0], (best.cop_sys / full - 1.0) * 100.0, 100.0 * best.plr_request))
        return out

    text = _flat(page)
    assert set(decomposition.variant) == {"current"}
    ((shipped, _, most, at),) = gain("current", "ASHPB", "R32", 7.0)
    assert shipped < 0.0 < most
    assert (
        f"with the default maps the same model gains {most:.1f} % between full load and {at:.0f} % load, and loses "
        f"{-shipped:.1f} % between full load and the speed floor"
    ) in text
    assert "At small loads the compressor maps take back more than the heat exchangers give" in text
    a2a = gain("current", "ASHP")
    gains, prs = [row[0] for row in a2a], [row[1] for row in a2a]
    assert (
        f"at pressure ratios of {min(prs):.1f} to {max(prs):.1f} at full load, changes by "
        f"{min(gains):+.0f} to {max(gains):+.0f} %"
    ).replace("-", "−").replace("−", "-") in text


def test_the_overall_efficiency_along_the_7_45_curve(page: str, figure, sweep: pd.DataFrame) -> None:
    """'at +7/45 °C its overall efficiency (``eta_ov``) is 0.69 at the maximum, 0.73 at 70 % of it, 0.71 at the peak,
    0.64 at 30 % and 0.48 at the smallest load'."""
    curve, peak_pct = _curve(sweep, 7.0, 45.0), _shape(sweep, 7.0, 45.0)["peak_pct"]
    model, q_max = figure._model(), curve["q_max"]
    eta = []
    for duty in (0.999 * q_max, 0.7 * q_max, peak_pct / 100.0 * q_max, 0.3 * q_max, curve["q_floor_request"]):
        result, _ = figure.solve_at_leaving_water(model, 7.0, 45.0, duty, figure.WATER_FLOW_KG_S)
        assert result["failure_reason"] == "none", duty
        eta.append(result["eta_ov [-]"])
    assert (
        f"at +7/45 °C its overall efficiency (``eta_ov``) is {eta[0]:.2f} at the maximum, {eta[1]:.2f} at 70 % of it, "
        f"{eta[2]:.2f} at the peak, {eta[3]:.2f} at 30 % and {eta[4]:.2f} at the smallest load"
    ) in _flat(page), (eta, HINT)


def test_floor_note_quotes_the_fan_and_air_side_of_the_sweeps(page: str) -> None:
    """The least outdoor-fan flow and the largest air-side temperature change of the running rows, from the committed
    fixed-boundary sweeps: the ASHPB sweep at 9 kW R32, 7 degC air and water entering at 42.5 degC, and the whole
    ASHP sweep, whose last point in cooling has the fan turned down at the speed floor. The sweep records the size of
    the ASHP's change; its direction, cooled in heating and warmed in cooling, is read from the model."""
    from validation.fixed_boundary_plr import sweep

    from tmhp import AirSourceHeatPump

    data = REPO_ROOT / "validation" / "data" / "fixed_boundary_plr"
    water = pd.read_csv(data / "ashpb_sweep.csv")
    water = water[
        (water.refrigerant == "R32")
        & (water.capacity_W == 9000.0)
        & (water.t_outdoor_C == 7.0)
        & (water.t_sink_C == 42.5)
    ]
    air = pd.read_csv(data / "ashp_sweep.csv")
    # Below the floor the unit is off (no fan, no air side); the figures are of the rows that run.
    for frame in (water, air):
        assert frame.failure_reason.isin(["none", "compressor_min_speed"]).all()
    water, air = water[water.failure_reason == "none"], air[air.failure_reason == "none"]
    assert len(water) and len(air)
    note = _flat(_section(page, "Below the speed floor the model does not run", "Compare with other part-load curves"))
    assert (
        f"the outdoor fan stays above {math.floor(100 * water.fan_fraction.min()):.0f} % of rated flow over the "
        f"whole sweep and the air-side temperature drop stays within {water.air_dT_K.max():.2f} K"
    ) in note
    turned_down = air[air.fan_fraction < 0.2]
    assert len(turned_down) == 1 and turned_down.index[0] == air[air.duty == "cooling"].plr_request.idxmin()
    last, air = turned_down.iloc[0], air.drop(turned_down.index)
    assert last.rps == pytest.approx(15.0)
    change = air.groupby("duty").air_dT_K.max()
    assert (
        f"In the ASHP sweep the fan stays above {math.floor(100 * air.fan_fraction.min()):.0f} %, and the outdoor air "
        f"cools by at most {change['heating']:.1f} K in heating and warms by at most {change['cooling']:.1f} K in "
        f"cooling, but for the last point in cooling: there the compressor is at its lowest speed, the fan at "
        f"{100 * last.fan_fraction:.0f} % of rated flow, and the air warms by {last.air_dT_K:.1f} K."
    ) in note
    for capacity, ref, duty, outdoor, room in sweep.ASHP_CASES:
        largest = last if duty == "cooling" else air.loc[air[air.duty == duty].air_dT_K.idxmax()]
        unit = AirSourceHeatPump(hp_capacity=capacity, ref=ref, **sweep.CYCLE_SETTINGS)
        sign = 1.0 if duty == "cooling" else -1.0
        row = unit.analyze_steady(sign * capacity * largest.plr_request, outdoor, room, return_dict=True, verbose=False)
        # Warmer in cooling, colder in heating: the sign of the request.
        assert row["T_ou_a_out [°C]"] - row["T_ou_a_in [°C]"] == pytest.approx(sign * largest.air_dT_K, rel=1e-6), duty


def test_floor_note_quotes_the_shortfall_penalty(page: str) -> None:
    """'A candidate that falls more than 2 % short of the request is given a penalty in place of that figure, scaled
    by one plus its fractional shortfall': the objective's shortfall allowance
    (``tmhp._opt_utils.DEFAULT_SHORTFALL_TOLERANCE``). Within it, up to and including a shortfall of exactly 2 %, a
    candidate is scored on its input per unit of heat, scaled to the request; beyond it, on the penalty the caller passes (the boiler's default ``PENALTY``, the
    air-to-air unit's ``OBJ_INFEASIBLE``) times one plus the shortfall, whatever its input. The page states no ranking
    between the two, which the code does not guarantee once a candidate's input exceeds the penalty.

    'the ASHP unit scores a candidate already at its top compressor speed on its shortfall in watts instead':
    its objective (``AirSourceHeatPump._optimize_operation``) returns ``OBJ_CAPACITY_LIMITED`` plus the shortfall [W]
    for a candidate at ``rps_max`` before it calls the objective above; the boiler's (``_OutdoorSearch._rank``) has no
    such branch."""
    from tmhp._opt_utils import DEFAULT_SHORTFALL_TOLERANCE, PENALTY, specific_energy_objective
    from tmhp.air_source_heat_pump import OBJ_INFEASIBLE, AirSourceHeatPump
    from tmhp.air_source_heat_pump_boiler import _OutdoorSearch

    note = _flat(_section(page, "Below the speed floor the model does not run", "Compare with other part-load curves"))
    match = re.search(
        r"A candidate that falls more than (\d+) % short of the request is given a penalty in place of that figure, "
        r"scaled by one plus its fractional shortfall; the ASHP unit scores a candidate already at its top "
        r"compressor speed on its shortfall in watts instead\.",
        note,
    )
    assert match, "the speed-floor note should state what a candidate short of the request is given"
    assert "ranks after" not in note
    allowance = int(match.group(1)) / 100.0
    assert allowance == DEFAULT_SHORTFALL_TOLERANCE
    request = 10_000.0
    # Within the allowance a candidate is scored on its input per unit of heat; beyond it, on the penalty.
    delivered_inside = request * (1.0 - 0.9 * allowance)
    inside = specific_energy_objective(2_500.0, delivered_inside, request)
    assert inside == pytest.approx(2_500.0 / delivered_inside * request, rel=1e-12)
    beyond = specific_energy_objective(2_500.0, request * (1.0 - 1.1 * allowance), request)
    assert inside < PENALTY <= beyond
    # The boundary itself, as both searches call the objective (surplus credited, ``Q_storable=math.inf``): a
    # candidate exactly 2 % short is scored on its input, one 2.002 % short on the penalty.
    at_edge, past_edge = request * (1.0 - allowance), request * (1.0 - 1.001 * allowance)
    for penalty in (PENALTY, OBJ_INFEASIBLE):
        edge = specific_energy_objective(2_500.0, at_edge, request, math.inf, penalty=penalty)
        assert edge == pytest.approx(2_500.0 / at_edge * request, rel=1e-12)
        past = specific_energy_objective(2_500.0, past_edge, request, math.inf, penalty=penalty)
        assert past == pytest.approx(penalty * (1.0 + 1.001 * allowance), rel=1e-12)
    for penalty in (PENALTY, OBJ_INFEASIBLE):
        for shortfall in (1.1 * allowance, 0.5):
            for E_tot in (1.0, 2_500.0, 5.0e7):
                value = specific_energy_objective(E_tot, request * (1.0 - shortfall), request, penalty=penalty)
                assert value == pytest.approx(penalty * (1.0 + shortfall), rel=1e-12)
    # The air-to-air exception at the top speed, ahead of the objective above; the boiler has none.
    a2a = inspect.getsource(AirSourceHeatPump._optimize_operation)
    top = re.search(
        r'if perf\.get\("capacity_clamped"\) == CAPACITY_CLAMPED_MAX:(.*?)return OBJ_CAPACITY_LIMITED \+ shortfall',
        a2a,
        re.S,
    )
    assert top, "the air-to-air objective should score a candidate at the top speed by its shortfall"
    assert "shortfall: float = max(abs(Q_r_iu) - delivered, 0.0)" in top.group(1)
    assert a2a.index("return OBJ_CAPACITY_LIMITED + shortfall") < a2a.index("specific_energy_objective(")
    boiler = inspect.getsource(_OutdoorSearch._rank)
    assert "specific_energy_objective(" in boiler
    assert "CAPACITY_CLAMPED_MAX" not in boiler and '"max"' not in boiler


def test_floor_note_quotes_the_floor_match_tolerance(page: str) -> None:
    """'A run on the speed floor delivers at most about 0.01 % more than the request': the searches' tolerance
    (``tmhp._opt_utils.FLOOR_MATCH_RTOL``), which the off decision shares (``tmhp.min_capacity.MIN_CAPACITY_RTOL``),
    and which no running row of the committed fixed-boundary sweeps exceeds."""
    from tmhp._opt_utils import FLOOR_MATCH_RTOL
    from tmhp.min_capacity import MIN_CAPACITY_RTOL

    note = _flat(_section(page, "Below the speed floor the model does not run", "Compare with other part-load curves"))
    match = re.search(r"A run on the speed floor delivers at most about (\d+(?:\.\d+)?) % more than the request", note)
    assert match, "the speed-floor note should state how far above the request a floor run can deliver"
    assert float(match.group(1)) / 100.0 == pytest.approx(FLOOR_MATCH_RTOL, rel=1e-12)
    assert MIN_CAPACITY_RTOL == FLOOR_MATCH_RTOL
    # A floor row runs while the request is at least (1 - rtol) of what it delivers.
    ceiling = 1.0 / (1.0 - FLOOR_MATCH_RTOL) - 1.0
    data = REPO_ROOT / "validation" / "data" / "fixed_boundary_plr"
    for name in ("ashpb_sweep.csv", "ashp_sweep.csv"):
        rows = pd.read_csv(data / name)
        running = rows[rows.failure_reason == "none"]
        assert len(running), name
        excess = running.q_delivered_W.abs() / running.q_request_W.abs() - 1.0
        assert excess.max() <= ceiling, f"{name}: a running row delivers {excess.max():.3e} above its request"


def test_floor_note_quotes_the_cold_floor(page: str, sweep: pd.DataFrame) -> None:
    cold = _curve(sweep, -7.0, 45.0)
    expected = (
        f"the floor machine has a COP of {cold['floor']:.2f} and delivers {cold['q_min'] / 1000:.2f} kW "
        f"({cold['floor_of_nameplate_pct']:.0f} % of the nameplate); the requests below it are off"
    )
    note = _flat(_section(page, "Below the speed floor the model does not run", "Compare with other part-load curves"))
    assert expected in note, f"the speed-floor note should read {expected!r}. {HINT}."


def test_the_certified_chart_holds_the_trajectory_and_the_band(
    page: str, trajectory: pd.DataFrame, band: pd.DataFrame
) -> None:
    chart = _chart("part-load-certified")
    drawn = {(s["panel"], s["name"]): s for s in chart["series"]}
    assert drawn[0, "TMHP"]["y"] == pytest.approx(trajectory.cop.tolist(), abs=6e-4), HINT
    assert drawn[0, "Certified, 90th percentile"]["y"] == pytest.approx(band.cop_p90.tolist(), abs=6e-4)
    assert drawn[0, "Certified, 90th percentile"]["base"] == pytest.approx(band.cop_p10.tolist(), abs=6e-4)
    assert drawn[0, "Certified, median"]["y"] == pytest.approx(band.cop_median.tolist(), abs=6e-4)
    for name, column in (("Asked for", "q_required_W"), ("Delivered", "q_delivered_W")):
        assert drawn[1, name]["y"] == pytest.approx((trajectory[column] / 1000).tolist(), abs=6e-4), HINT
    for row in chart["table"]["rows"]:
        k, m = band.loc[row[0]], trajectory.loc[row[0]]
        expected = [k.t_outdoor_C, m.lwt_C, 100 * k.plr, k.cop_p10, k.cop_p25, k.cop_median, k.cop_p75, k.cop_p90]
        assert row[1:] == pytest.approx([*expected, m.cop, m.q_required_W / 1000, m.q_delivered_W / 1000], abs=6e-4)
    text = _flat(page)
    lwt = [f"{t:.0f}" for t in trajectory.lwt_C]
    assert f"lowers the flow temperature with the load: {', '.join(lwt[:3])} and {lwt[3]} °C" in text
    assert f"rises from {trajectory.cop['A']:.2f} at A to {trajectory.cop['D']:.2f} at D" in text, HINT


def test_the_page_counts_the_certified_records_as_the_data_does(page: str) -> None:
    """The units behind the grey area of the chart are those of one application, not of the whole source."""
    records = pd.read_csv(KEYMARK).groupby("application").n.agg(["min", "max"])
    assert (records["min"] == records["max"]).all(), "the four points of an application are read from the same records"
    low, medium = records.at["low", "max"], records.at["medium", "max"]
    text = _flat(page)
    assert f"against {low:,} certified units" in text
    assert f"The chart reads the {low:,} records of the low-temperature application" in text
    assert f"the source holds {low + medium:,} records" in text


def test_delivered_callout_quotes_the_trajectory(page: str, trajectory: pd.DataFrame) -> None:
    text = _flat(page)
    d, b = trajectory.loc["D"], trajectory.loc["B"]
    assert f"{d.q_delivered_W / 1000:.2f} kW where {d.q_required_W / 1000:.2f} kW is required" in text, HINT
    assert f"At B the {b.q_delivered_W / 1000:.2f} kW is the mean over frosting and defrost" in text, HINT


def test_trajectory_claims_hold(page: str, figure, trajectory: pd.DataFrame, band: pd.DataFrame) -> None:
    """Where in the certified band each point of the R32 9 kW trajectory sits, as the page states it.

    'rises monotonically A -> D. It sits inside the certified band at A, between the 75th and the 90th percentile, and
    below it at B, C and D', and the sentences under it. With the 21-constant maps (before #442) C and D were inside;
    if a point moves to another band position, or enters or leaves the band, this fails.
    """
    cop = trajectory.cop
    assert list(cop.index) == ["A", "B", "C", "D"]
    assert cop.is_monotonic_increasing, cop.to_dict()
    text = _flat(page)
    assert band.at["A", "cop_p75"] < cop["A"] < band.at["A", "cop_p90"]
    short = [band.at[point, "cop_p10"] - cop[point] for point in "BCD"]
    assert min(short) > 0.0
    assert (
        "rises monotonically A → D. It sits inside the certified band at A, between the 75th and the 90th percentile, "
        f"and below it at B, C and D, by {short[0]:.2f}, {short[1]:.2f} and {short[2]:.2f}."
    ) in text
    model = figure._model()
    least = model.dT_superheat + model.dT_hx_min
    for point, row in trajectory.iterrows():
        result, _ = figure.solve_at_leaving_water(
            model, row.t_outdoor_C, row.lwt_C, row.q_delivered_W, figure.WATER_FLOW_KG_S
        )
        assert result["T_ou_a_in [°C]"] - result["T_ref_evap_sat [°C]"] == pytest.approx(least, abs=1e-6), point
    assert (
        f"At all four points the outdoor coil runs at the smallest approach its superheat admits, {least:.1f} K"
    ) in text
    # C and D deliver more than the point asks for; A and B modulate to it.
    assert not trajectory.loc[["A", "B"], "clamped"].any()
    assert trajectory.loc[["C", "D"], "clamped"].all()
    # Three of the four run below the speeds of the maps' data.
    rps = trajectory.rps
    assert rps["A"] > 30.0 > rps["B"] and f"{rps['C']:.0f}" == f"{rps['D']:.0f}"
    assert f"The compressor turns at {rps['B']:.0f} rev/s at B and at {rps['C']:.0f} rev/s at C and D." in text


def test_trajectory_check_counts_quote_the_study(page: str) -> None:
    """'the defaults pass that shape check in 16 and the level check ... in none', as the committed verdict has it, and
    the warning that says what it was with the maps before, in agreement with the page of the maps."""
    verdict = pd.read_csv(REPO_ROOT / "validation" / "data" / "en14825_trend_verdict.csv")
    defaults = verdict[verdict.variant == "defaults"]
    text = _flat(page)
    assert "counts the number of cases whose COP(D)/COP(A) lies inside the certified population's p10–p90" in text
    assert f"runs this trajectory for {len(defaults)} cases" in text
    assert (
        f"On the study's {len(defaults)} cases the defaults pass that shape check in "
        f"{int(defaults.C3_gradient.sum())} and the level check (every point inside its p10–p90) in none"
    ) in text
    # The shape check of the page is the study's D/A criterion, and the level check every point inside.
    assert (defaults.C2_level == (defaults.points_inside == 4)).all()
    assert not defaults.C2_level.any()
    failed = defaults[~defaults.C3_gradient]
    assert (failed.application == "low").all()
    low = pd.read_csv(KEYMARK).query("application == 'low'").set_index("point").cop_median
    assert (failed.gradient_DA < low["D"] / low["A"]).all()
    assert (
        f"The {len(failed)} cases that fail the shape check are of the low-temperature application, and their COP rises "
        "too little."
    ) in text
    assert defaults.pct_A.between(10.0, 90.0).all() and (defaults[["pct_B", "pct_C"]] < 10.0).all(axis=None)
    below_at_D = int((defaults.pct_D < 10.0).sum())
    assert (defaults.pct_D < 90.0).all()
    assert (
        "In each of the 30 cases point A is inside and points B and C are below their 10th percentile; point D is below "
        f"it in {below_at_D}."
    ) in text
    # The worse result, in the open: the counts of now from the record, those of the 21-constant maps as
    # validation/compressor-maps states them.
    points, inside, passed = 4 * len(defaults), int(defaults.points_inside.sum()), int(defaults.C3_gradient.sum())
    assert (
        f"Over the {len(defaults)} cases of the EN 14825 study {inside} of the {points} points are inside the band, "
        f"against 90 with the maps before. The rise of COP from A to D is inside the certified range in {passed} cases, "
        "against all 30."
    ) in text
    maps = _flat((PAGE.parent / "compressor-maps.rst").read_text(encoding="utf-8"))
    assert (
        f"{inside} of the {points} points of the thirty runs lie inside the certified band against 90, and {passed} runs "
        "pass the gradient criterion against all 30."
    ) in maps


# ---------------------------------------------------------------------------
# CSV -> code
# ---------------------------------------------------------------------------
def _mismatches(fresh: pd.DataFrame, committed: pd.DataFrame, label: str) -> list[str]:
    fresh = pd.read_csv(io.StringIO(fresh.to_csv(index=False)))
    assert list(fresh.columns) == list(committed.columns), f"{label}: columns changed. {HINT}."
    assert len(fresh) == len(committed), f"{label}: {len(fresh)} rows now, {len(committed)} committed. {HINT}."
    out = []
    for i in range(len(fresh)):
        for column in fresh.columns:
            new, old = fresh.at[i, column], committed.at[i, column]
            if isinstance(new, float) and isinstance(old, float):
                if (math.isnan(new) and math.isnan(old)) or new == pytest.approx(old, rel=1e-6, abs=1e-9):
                    continue
            elif new == old:
                continue
            out.append(f"{label} row {i} {column}: committed {old!r}, now {new!r}")
    return out


@pytest.fixture(scope="module")
def figure():
    import scripts.validation.part_load_figure as figure

    return figure


def test_committed_csvs_are_what_the_model_gives(figure) -> None:
    mismatches = _mismatches(
        pd.DataFrame(figure.sweep_fixed_temperatures()),
        pd.read_csv(DATA / "sweep.csv"),
        "sweep.csv",
    )
    mismatches += _mismatches(
        pd.DataFrame(figure.trajectory_en14825()),
        pd.read_csv(DATA / "trajectory.csv"),
        "trajectory.csv",
    )
    mismatches += _mismatches(
        pd.DataFrame(figure.sweep_entering_water()),
        pd.read_csv(DATA / "entering_water.csv"),
        "entering_water.csv",
    )
    assert not mismatches, f"validation/data/part_load_figure: {HINT}.\n  " + "\n  ".join(mismatches[:15])


def test_the_cold_rise_is_the_defrost_adjustment(
    page: str, figure, sweep: pd.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    """'that easing is what makes the curve rise below the nameplate duty. Without it (defrost=False) the same
    curve reads COP 2.96 at the nameplate duty (77 rev/s), 3.00 at 75 % of it and 2.15 at the speed floor (19 % of
    the nameplate): within 2 % of its nameplate-duty value down to 54 % of the nameplate, and 28 % under it at the
    end of the curve. With the adjustment the curve rises 5.6 % ... against 1.4 % without, and ends at the floor
    25.3 % under ..., against 27.5 % under it without.' (#280: the frost at the evaporating temperature) and the
    floor point it names (15 rev/s, its pressure ratio and efficiencies)."""
    frosted = _curve(sweep, -7.0, 45.0)
    monkeypatch.setattr(figure, "MODEL_SETTINGS", {**figure.MODEL_SETTINGS, "defrost": False})
    model = figure._model()
    # The page's sweep without frost; its floor row is the machine at the floor.
    curve = pd.DataFrame(figure.sweep_fixed_temperatures(conditions=((-7.0, 45.0),)))
    assert curve.failure_reason.isin(["none", "compressor_min_speed"]).all()
    floor = curve[curve.at_floor].iloc[0]
    requests = (figure.NOMINAL_W, 0.75 * figure.NOMINAL_W)
    rows = pd.DataFrame([figure._sweep_row(model, -7.0, 45.0, q, frosted["q_max"], nameplate=False) for q in requests])
    assert (rows.failure_reason == "none").all()
    cop = np.append(rows.cop.to_numpy(), floor.cop)
    text = _flat(page)
    # "within 2 % ... down to N % of the nameplate", over the page's sweep from the nameplate duty down: the run of
    # requests next to the nameplate duty whose COP stays within 2 % of it, and the end of the curve under it.
    at_nameplate = float(curve[curve.is_nameplate].cop.iloc[0])
    below = curve[(curve.q_request_W <= figure.NOMINAL_W) & (curve.failure_reason == "none")].sort_values(
        "q_request_W", ascending=False
    )
    within = (below.cop / at_nameplate - 1.0).abs() < 0.02
    held = below[within.cumprod().astype(bool)]
    assert len(held) > 1 and not within.all(), below.cop.to_numpy()
    held_down_to = float(held.q_delivered_W.min()) / figure.NOMINAL_W * 100.0
    end_under = (1.0 - cop[2] / cop[0]) * 100.0
    assert end_under > 2.0
    # The frost-free floor delivers its own heat, more than the frosted floor's mean over frosting and defrost.
    frost_free_floor_pct = float(floor.q_delivered_W) / figure.NOMINAL_W * 100.0
    assert frost_free_floor_pct > frosted["floor_of_nameplate_pct"]
    assert (
        f"the same curve reads COP {cop[0]:.2f} at the nameplate duty ({rows.rps.iloc[0]:.0f} rev/s), {cop[1]:.2f} at "
        f"75 % of it and {cop[2]:.2f} at the speed floor ({frost_free_floor_pct:.0f} % of the "
        f"nameplate): within 2 % of its nameplate-duty value down to {held_down_to:.0f} % of the nameplate, and "
        f"{end_under:.0f} % under it at the end of the curve"
    ) in text, f"frost-free -7/45 °C: {cop}, held to {held_down_to:.1f} %, {end_under:.1f} % under. {HINT}."
    # The frosted curve's rise below the nameplate duty is the adjustment easing: it rises more than the
    # frost-free curve to 75 % of the nameplate, and ends less far under its nameplate-duty value at the floor.
    rise_75, free_75 = frosted["at_75"] / frosted["at_nameplate"] - 1.0, cop[1] / cop[0] - 1.0
    assert rise_75 > 0.02 + free_75
    free_gain = 100.0 * (cop[2] / cop[0] - 1.0)
    assert free_gain < frosted["gain_pct"] < 0.0
    assert (
        f"With the adjustment the curve rises {100 * rise_75:.1f} % from the nameplate duty to 75 % of it, against "
        f"{100 * free_75:.1f} % without, and ends at the floor {-frosted['gain_pct']:.1f} % under its nameplate-duty "
        f"value, against {-free_gain:.1f} % under it without"
    ) in text
    # The floor point: below the maps' data in speed, its efficiencies as the page states them.
    monkeypatch.setattr(figure, "MODEL_SETTINGS", {**figure.MODEL_SETTINGS, "defrost": True})
    model = figure._model()
    from tmhp.compressor_efficiency import DOMAIN

    results = [
        figure.solve_at_leaving_water(model, -7.0, 45.0, q, figure.WATER_FLOW_KG_S)[0]
        for q in (figure.NOMINAL_W, frosted["q_floor_request"])
    ]
    full, low = results
    speed_floor = DOMAIN.rps_range[0]
    assert low["failure_reason"] == "none"
    assert low["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=2e-3) and model.rps_min < speed_floor
    assert low["efficiency_extrapolated"] and not full["efficiency_extrapolated"]

    assert low["eta_ov [-]"] < full["eta_ov [-]"] and low["f_loss [-]"] > full["f_loss [-]"]
    assert (
        f"runs at {model.rps_min:.0f} rev/s and a pressure ratio of {low['pr_cmp [-]']:.1f}, with an overall "
        f"efficiency (``eta_ov``) of {low['eta_ov [-]']:.3f} against {full['eta_ov [-]']:.3f} at the nameplate "
        f"duty, and a larger share of its electrical input leaves the shell as heat (``f_loss``): "
        f"{low['f_loss [-]']:.3f} against {full['f_loss [-]']:.3f}"
    ) in text
    assert f"The maps' data start at {speed_floor:.0f} rev/s" in text


def test_max_capacity_paragraph_describes_the_model(page: str, figure, sweep: pd.DataFrame) -> None:
    """'A request above what the machine can deliver is answered at the top speed ... capacity_clamped == "max" ...
    Q_max [W] ... Q_request [W]; a larger request gives the same point. Below the ceiling Q_max [W] is NaN ...
    three times the nameplate ... For ASHP (AirSourceHeatPump), read the same ceiling from a method'."""
    from tmhp import AirSourceHeatPump

    w35 = _curve(sweep, 7.0, 35.0)
    model = figure._model()
    assert figure.MAX_PROBE_W == 3.0 * figure.NOMINAL_W
    assert figure.maximum_capacity(model, 7.0, 35.0) == pytest.approx(w35["q_max"], rel=1e-9)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OperatingLimitWarning)
        # 19.2 kW at 7/35 °C with the wet outdoor coil (#279): twice the nameplate is below it, 2.5 times above.
        assert w35["q_max"] < 2.5 * figure.NOMINAL_W
        for request in (2.5 * figure.NOMINAL_W, 3.0 * figure.NOMINAL_W):
            result, _ = figure.solve_at_leaving_water(model, 7.0, 35.0, request, figure.WATER_FLOW_KG_S)
            assert result["capacity_clamped"] == "max" and result["capacity_binding"] == "compressor"
            assert result["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_max)
            assert result["Q_max [W]"] == pytest.approx(w35["q_max"], rel=1e-4)  # a larger request, the same point
            assert result["Q_request [W]"] == pytest.approx(request)
        below, _ = figure.solve_at_leaving_water(model, 7.0, 35.0, figure.NOMINAL_W, figure.WATER_FLOW_KG_S)
    assert below["capacity_clamped"] is None and math.isnan(below["Q_max [W]"])
    # The air-to-air method returns the ceiling the sweep's maximum column holds.
    from validation.analysis import ashp_trend as at

    ashp = pd.read_csv(ASHP_SWEEP)
    row = ashp[
        (ashp.duty == "heating") & (ashp.capacity_kW == 3.5) & (ashp.refrigerant == "R32") & (ashp.t_outdoor_C == 7.0)
    ]
    unit = AirSourceHeatPump(hp_capacity=3500.0, ref="R32", **at.SWEEP_SETTINGS)
    assert unit.max_capacity(7.0, 20.0, mode="heating")["Q_max [W]"] == pytest.approx(row.q_max_W.iloc[0], rel=1e-9)
    text = _flat(page)
    for phrase in (
        'capacity_clamped == "max"',
        'capacity_binding == "compressor"',
        "that heat as ``Q_max [W]``",
        "and the request as ``Q_request [W]``",
        "a larger request gives the same point",
        "the figure uses three times the nameplate",
        'max_capacity(T0, T_a_room, mode=...)["Q_max [W]"]',
    ):
        assert phrase in text, phrase


def test_trajectory_frost_paragraph_is_what_the_model_returns(
    page: str, figure, trajectory: pd.DataFrame, band: pd.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The trajectory without the frost adjustment and with it at the estimated coil temperature, the
    frost-free duty and the evaporating temperature at B, and the share of the correlation's correction each
    point keeps."""
    from tmhp.defrost import DefrostModel

    def run(defrost) -> pd.DataFrame:
        monkeypatch.setattr(figure, "MODEL_SETTINGS", {**figure.MODEL_SETTINGS, "defrost": defrost})
        rows = pd.DataFrame(figure.trajectory_en14825()).set_index("point")
        assert (rows.failure_reason == "none").all()
        return rows

    without, correlation = run(False).cop, run(DefrostModel(coil_temperature="correlation")).cop
    shipped = trajectory.cop
    text = _flat(page)
    # The frost-free A is above the band.
    assert without["A"] > band.at["A", "cop_p90"]
    assert (
        f"Without the frost and defrost adjustment the same trajectory reads {without['A']:.2f} at A, above "
        f"the 90th percentile ({band.at['A', 'cop_p90']:.2f}), and {without['B']:.2f} at B"
    ) in text
    assert correlation["B"] < band.at["B", "cop_p10"]
    assert (
        f"it reads {correlation['A']:.2f} at A and {correlation['B']:.2f} at B, below the 10th percentile at B" in text
    )
    # Frost acts on A and B only (C and D are above the 5 degC limit of the adjustment).
    assert (without[["C", "D"]] - shipped[["C", "D"]]).abs().max() < 1e-9
    monkeypatch.setattr(figure, "MODEL_SETTINGS", {**figure.MODEL_SETTINGS, "defrost": True})
    model = figure._model()
    label, t_outdoor, lwt, load_ratio = figure.EN14825_LOW[1]
    assert label == "B"
    result, _ = figure.solve_at_leaving_water(
        model, t_outdoor, lwt, figure.DESIGN_LOAD_W * load_ratio, figure.WATER_FLOW_KG_S
    )
    frost_free = result["Q_ref_tank_frost_free [W]"]
    assert result["T_frost_coil [°C]"] == result["T_ref_evap_sat [°C]"]
    assert (
        f"the unit at B delivers {frost_free / 1000:.2f} kW frost-free and evaporates at "
        f"{result['T_ref_evap_sat [°C]']:.2f} °C, where the estimated coil temperature is "
        f"{0.82 * t_outdoor - 8.589:.2f} °C"
    ) in text
    assert f"machine that delivers {frost_free / 1000:.2f} kW frost-free" in text
    kept = {p: (without[p] - shipped[p]) / (without[p] - correlation[p]) for p in "AB"}
    assert f"at A the unit keeps {kept['A']:.2f} of the correlation's correction, at B {kept['B']:.2f} of it" in text


# ---------------------------------------------------------------------------
# air-to-air section: prose -> CSV (the rerun against the model is a sample, in test_study_results_current)
# ---------------------------------------------------------------------------
A2A_CONDITIONS = (
    ("heating", -7.0),
    ("heating", 2.0),
    ("heating", 7.0),
    ("cooling", 35.0),
    ("cooling", 30.0),
    ("cooling", 25.0),
)
A2A_NAMEPLATE_W = 3500.0


@pytest.fixture(scope="module")
def ashp() -> pd.DataFrame:
    sweep = pd.read_csv(ASHP_SWEEP)
    return sweep[(sweep.capacity_kW == 3.5) & (sweep.refrigerant == "R32")]


def _a2a_curve(ashp: pd.DataFrame, duty: str, t_outdoor: float) -> dict:
    rows = ashp[(ashp.duty == duty) & (ashp.t_outdoor_C == t_outdoor)].sort_values(
        ["delivered_fraction_of_max", "plr_nameplate"]
    )
    q_max = float(rows.q_max_W.iloc[0])
    assert (rows.q_max_W == q_max).all()
    low, top = rows.iloc[0], rows.iloc[-1]
    assert top.delivered_fraction_of_max == pytest.approx(1.0, rel=1e-3) and top.capacity_clamped == "max"
    assert low.capacity_clamped == "min" and low.rps == pytest.approx(15.0, rel=2e-3)
    # The ceiling is the top speed's unless another limit binds first, and then it is at a lower speed.
    assert (top.capacity_binding == "compressor") == (top.rps == pytest.approx(120.0)), (top.capacity_binding, top.rps)
    nameplate = rows[rows.plr_nameplate == 1.0].iloc[0]
    distinct = rows.drop_duplicates("delivered_fraction_of_max")
    inside = rows[~rows.efficiency_extrapolated]
    return {
        "q_min": float(low.q_delivered_W),
        "q_max": q_max,
        "nameplate_of_max_pct": A2A_NAMEPLATE_W / q_max * 100.0,
        "floor": float(low.cop_sys),
        "top": float(top.cop_sys),
        "at_nameplate": float(nameplate.cop_sys),
        "top_rps": float(top.rps),
        "top_binding": str(top.capacity_binding),
        "rise_pct": (float(low.cop_sys) / float(top.cop_sys) - 1.0) * 100.0,
        "peak": float(distinct.cop_sys.max()),
        "peak_pct": float(distinct.delivered_fraction_of_max[distinct.cop_sys.idxmax()]) * 100.0,
        "peaks_once": _peaks_once(distinct.cop_sys.to_numpy()),
        "inside_min_pct": float(inside.delivered_fraction_of_max.min()) * 100.0,
        "inside_max_pct": float(inside.delivered_fraction_of_max.max()) * 100.0,
    }


def _peaks_once(cop: np.ndarray) -> bool:
    """COP from the minimum (first) to the maximum (last): up at every step to one peak inside, down after it."""
    k = int(np.argmax(cop))
    steps = np.diff(cop)
    return bool(0 < k < len(cop) - 1 and (steps[:k] > 0).all() and (steps[k:] < 0).all())


def _span(values: list[float]) -> str:
    """'28–32' for a set of rounded percentages, '45' when they agree."""
    lo, hi = round(min(values)), round(max(values))
    return f"{lo}–{hi}" if lo != hi else f"{lo}"


def test_the_air_to_air_chart_holds_the_sweep(page: str, ashp: pd.DataFrame) -> None:
    curves, chart = _curves("part-load-air"), _chart("part-load-air")
    table = {(row[0], row[1].replace("−", "-")): row[2:] for row in chart["table"]["rows"]}
    assert len(curves) == len(table) == len(A2A_CONDITIONS)
    for duty, t_outdoor in A2A_CONDITIONS:
        c = _a2a_curve(ashp, duty, t_outdoor)
        key = (duty.capitalize(), f"{t_outdoor:.0f} °C")
        rows = ashp[(ashp.duty == duty) & (ashp.t_outdoor_C == t_outdoor)].sort_values("q_delivered_W")
        assert curves[key]["x"] == pytest.approx((100 * rows.q_delivered_W / rows.q_max_W).tolist(), abs=0.06), key
        assert curves[key]["y"] == pytest.approx(rows.cop_sys.tolist(), abs=6e-4), key
        low, most, floor, peak, _, rated, top = table[key]
        assert [low, most] == pytest.approx([c["q_min"] / 1000, c["q_max"] / 1000], abs=6e-4)
        cops = [c[k] for k in ("floor", "peak", "at_nameplate", "top")]
        assert [floor, peak, rated, top] == pytest.approx(cops, abs=6e-4)
    h7 = _a2a_curve(ashp, "heating", 7.0)
    assert (
        f"Heating at 7 °C, COP is {h7['top']:.2f} at the maximum, {h7['at_nameplate']:.2f} at 3.5 kW and "
        f"{h7['floor']:.2f} at the smallest load"
    ) in _flat(page), HINT


def test_air_to_air_prose_quotes_the_sweep(page: str, ashp: pd.DataFrame, sweep: pd.DataFrame) -> None:
    """'Each of the six curves rises as the load falls down to a peak at 29 to 38 % of the maximum, and falls from there
    to its end', how far under the peak each curve ends, the change from the maximum to the minimum against the
    air-to-water curves and the map-data coverage."""
    c = {(duty, t): _a2a_curve(ashp, duty, t) for duty, t in A2A_CONDITIONS}
    text = _flat(page)
    assert all(curve["peaks_once"] for curve in c.values())
    peaks = [v["peak_pct"] for v in c.values()]
    assert (
        f"Each of the six curves rises as the load falls down to a peak at {min(peaks):.0f} to {max(peaks):.0f} % of the "
        "maximum, and falls from there to its end"
    ) in text
    under = [(1.0 - v["floor"] / v["peak"]) * 100.0 for v in c.values()]
    expected = f"The COP at the end of each curve is {min(under):.0f} to {max(under):.0f} % under the peak"
    assert expected in text, f"{expected!r}. {HINT}."
    heating = [v["rise_pct"] for (d, _), v in c.items() if d == "heating"]
    cooling = [v["rise_pct"] for (d, _), v in c.items() if d == "cooling"]
    water = [_curve(sweep, t, lwt)["top_to_floor_pct"] for t, lwt in CONDITIONS]
    assert max(heating + cooling + water) < 0.0
    expected = (
        f"From the maximum to the minimum COP falls by {-max(heating):.0f} to {-min(heating):.0f} % in heating and by "
        f"{-max(cooling):.0f} to {-min(cooling):.0f} % in cooling, against {-max(water):.0f} to {-min(water):.0f} % for "
        "the ASHPB at"
    )
    assert expected in text, f"{expected!r}. {HINT}."
    span = {
        duty: (
            _span([v["inside_min_pct"] for (d, _), v in c.items() if d == duty]),
            _span([v["inside_max_pct"] for (d, _), v in c.items() if d == duty]),
        )
        for duty in ("heating", "cooling")
    }
    expected = (
        f"the flag is clear from {span['heating'][0]} % to {span['heating'][1]} % of the maximum in heating and from "
        f"{span['cooling'][0]} % to {span['cooling'][1]} % in cooling"
    )
    assert expected in text, f"{expected!r}. {HINT}."
    assert min(v["inside_min_pct"] for (d, _), v in c.items() if d == "cooling") > 37.0
    assert "In cooling everything below about 38 % of the maximum lies outside the data of the compressor maps" in text
    # "The maximum is the top speed's, 120 rev/s, except in heating at +7 °C: ... the ceiling is at 108.4 rev/s".
    below_top = {key: v for key, v in c.items() if v["top_binding"] != "compressor"}
    assert list(below_top) == [("heating", 7.0)], below_top
    h7 = below_top["heating", 7.0]
    assert (
        "The maximum is the top speed's, 120 rev/s, except in heating at +7 °C: there a coil reaches its largest "
        f"airflow first and the ceiling is at {h7['top_rps']:.1f} rev/s "
        f'(``capacity_binding == "{h7["top_binding"]}"``)'
    ) in text
    air = ashp.q_air_delivered_W / ashp.q_delivered_W - 1.0
    bound = math.ceil(air.abs().max() * 1000.0) / 10.0  # rounded up: "at most"
    assert f"by at most {bound:.1f} % over the six curves" in text


def test_extrapolation_split_draws_dashed_where_flagged() -> None:
    """The figure helper: solid on the map data, dashed where either end of a segment is flagged, one legend line."""
    import sys

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    sys.path.insert(0, str(REPO_ROOT / "scripts" / "visualization"))
    from _dmpl_common import plot_extrapolation_split

    fig, ax = plt.subplots()
    plot_extrapolation_split(ax, [0, 1, 2, 3, 4], [0, 1, 2, 3, 4], [True, False, False, False, True], label="s")
    lines = ax.get_lines()
    legend, runs = lines[0], lines[1:]
    assert legend.get_label() == "s" and len(legend.get_xdata()) == 0 and legend.get_linestyle() == "-"
    assert [list(line.get_xdata()) for line in runs] == [[0, 1], [1, 2, 3], [3, 4]]
    assert [line.get_linestyle() for line in runs] == ["--", "-", "--"]
    with pytest.raises(ValueError):
        plot_extrapolation_split(ax, [0, 1], [0, 1], [True])
    n = len(ax.get_lines())
    plot_extrapolation_split(ax, [], [], [], label="empty")
    assert len(ax.get_lines()) == n
    plot_extrapolation_split(ax, [5], [5], [False], marker="s")  # one point: a marker, the caller's if given
    assert ax.get_lines()[-1].get_marker() == "s" and ax.get_lines()[-1].get_linestyle() == "None"
    plt.close(fig)
