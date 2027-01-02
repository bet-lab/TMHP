"""Part-load behaviour of the air-to-air model, and what it can be judged against.

Everything the repository had on part load was air-to-water: the EN 14825
trajectory, the certified band, the fixed-temperature sweep, the tests. The
air-to-air class was covered by static catalogue parity alone -- seven units on
rating grids that sweep source and sink temperature and never sweep load. This
module fills that gap.

Two things are computed, and they are different curves:

* **a fixed-temperature sweep** -- hold both air temperatures, lower the duty.
  This isolates what the correlations and the heat exchangers do when only the
  load moves.
* **the EN 14825 trajectory** -- lower the load and the outdoor temperature
  together, the way the standard does. This is the curve that can be held
  against declared data.

Both duties are run. Air-to-air is sold on its cooling capacity, so cooling is
the nameplate duty, but the certified declarations carry heating as well and
the model is expected to reproduce both. The cooling points run at the
library's default room humidity, which is that of the standards' indoor air,
27 degC dry bulb / 19 degC wet bulb.

The reference
-------------
``validation.extraction.keymark_declared --family air-to-air`` reads the
Keymark air-to-air declarations that the air-to-water filter used to drop:
19 models, 3 manufacturers, heating and cooling.

That is a reference, not a reference *distribution*. Against the 9,162 models
behind the air-to-water band it is three orders of magnitude thinner, and
percentiles over 19 values describe the sample rather than the population. So
the verdict here scores only what a sample that small can support -- the shape
of the trajectory and its gradient -- and reports the declared spread as
min-max, never as p10-p90. The level is reported and not scored.

Run
---
``uv run python -m validation.analysis.ashp_trend``
``uv run python -m validation.analysis.ashp_trend --reuse``  (re-score only)
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from tmhp import AirSourceHeatPump
from validation.floor import at_floor as solve_at_floor
from validation.floor import at_lowest_step, floor_duty
from validation.parity.run import SPACE_CONDITIONING_COP_BASIS

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA = REPO_ROOT / "validation" / "data"
A2A_SUMMARY = DATA / "keymark_a2a_summary.csv"
A2A_DECLARED = DATA / "keymark_a2a_declared.csv"

OUT_SWEEP = DATA / "ashp_part_load_sweep.csv"
OUT_POINTS = DATA / "ashp_en14825_points.csv"
OUT_VERDICT = DATA / "ashp_en14825_verdict.csv"


class Duty(NamedTuple):
    """One operating duty: its sink condition and its EN 14825 test points."""

    name: str
    #: Indoor dry-bulb air temperature held at every test point [degC].
    t_room_C: float
    #: Sign applied to the requested duty in ``analyze_steady``: air-to-air
    #: takes a positive load as cooling and a negative one as heating.
    sign: float
    #: ``(label, outdoor air degC, part load of the design duty)``.
    points: tuple[tuple[str, float, float], ...]
    #: Fixed-temperature sweep conditions: outdoor air temperatures [degC].
    sweep_outdoor_C: tuple[float, ...]
    #: Design duty as a fraction of the nameplate, swept.
    oversizing: tuple[float, ...]


#: EN 14825 average climate. The part loads are the standard's own bin rule --
#: ``(T_j - 16) / (T_design - 16)`` with ``T_design`` -10 degC for heating and
#: 35 degC for cooling -- not a modelling choice.
HEATING = Duty(
    name="heating",
    t_room_C=20.0,
    sign=-1.0,
    points=(("A", -7.0, 0.88), ("B", 2.0, 0.54), ("C", 7.0, 0.35), ("D", 12.0, 0.15)),
    sweep_outdoor_C=(-7.0, 2.0, 7.0),
    oversizing=(0.55, 0.667, 0.75),
)
COOLING = Duty(
    name="cooling",
    t_room_C=27.0,
    sign=1.0,
    points=(("A", 35.0, 1.00), ("B", 30.0, 0.74), ("C", 25.0, 0.47), ("D", 20.0, 0.21)),
    sweep_outdoor_C=(35.0, 30.0, 25.0),
    oversizing=(0.80, 0.90, 1.00),
)
DUTIES = (HEATING, COOLING)

#: Nameplate cooling capacities and refrigerants spanning the air-to-air
#: validation set (Daikin RXM 2.0-5.0 kW R32, Fujitsu ASUH 2.64/3.52 kW R410A).
CONFIGURATIONS = (
    (2500.0, "R32"),
    (3500.0, "R32"),
    (5000.0, "R32"),
    (2640.0, "R410A"),
    (3520.0, "R410A"),
)

#: Part loads for the fixed-temperature sweep, nameplate as the denominator.
SWEEP_FRACTIONS = tuple(round(1.0 - 0.04 * i, 2) for i in range(23))  # 1.00 .. 0.12
#: The sweep goes on above the nameplate, in the same steps, up to the first
#: request at or above the unit's maximum capacity at the condition
#: (``AirSourceHeatPump.max_capacity``): that request is answered at the top
#: speed (``capacity_clamped == "max"``). The nameplate rows are what the sweep
#: held before; the verdict (:func:`score`) reads the trajectory only.
SWEEP_STEP = 0.04
#: No request lies within this share of the maximum, on either side: the last
#: request above the nameplate exceeds the maximum by at least this much, and
#: grid requests closer to it than this are skipped (:func:`_on_the_ceiling`). A
#: request within a few parts in 1e5 of the ceiling sits on the capacity limit,
#: and whether it comes back clamped differs between platforms.
CEILING_MARGIN = 0.01

#: Model settings, chosen for the question rather than left to the defaults.
#: The trajectory is held against declared values, which are measured with the
#: unit's defrosts, so it keeps frost and defrost; the fixed-temperature sweep
#: isolates what the correlations and the heat exchangers do as the load
#: moves, so it has none. The declared COP of a part-load condition belongs to
#: the capacity the unit runs at there (EN 14825 applies a cycling degradation
#: afterwards, in the bin calculation): a trajectory point below the smallest
#: continuous duty is solved at that duty (:mod:`validation.floor`), as
#: ``validation.analysis.en14825_trend`` does for air-to-water. A sweep point
#: below it is the unit off and has no COP.
TRAJECTORY_SETTINGS: dict = {"defrost": True}
SWEEP_SETTINGS: dict = {"defrost": False}
PROVENANCE = DATA / "provenance" / "ashp_trend.json"


def _run(
    model: AirSourceHeatPump,
    duty: Duty,
    load_w: float,
    t_outdoor: float,
    *,
    sweep_columns: bool = False,
    at_floor: bool = False,
    lowest_step: bool = False,
) -> dict | None:
    """One steady-state point, or None when the model declined to converge (or is off below its range).

    ``sweep_columns`` adds the result's ``capacity_binding`` (what stops a
    request at the ceiling: the compressor's top speed, or a coil at its largest
    airflow, ``"cycle"``, before it) and ``efficiency_extrapolated`` (the point
    lies outside the default compressor maps' data); the sweep records them so
    the figure can draw that stretch apart, the trajectory does not need them.
    With ``at_floor`` a request the speed floor delivers more than is solved
    at the bottom of the range (:func:`validation.floor.at_floor`: the least
    the floor was found to deliver, where the sweep's curve ends); with
    ``lowest_step`` at the unit's lowest step as EN 14825 declares it
    (:func:`validation.floor.at_lowest_step`: the most efficient operating
    point at the minimum speed). Either is flagged ``"min"`` in
    ``capacity_clamped``.
    """

    def solve(request_w: float) -> dict:
        result = model.analyze_steady(
            Q_r_iu=request_w,
            T0=t_outdoor,
            T_a_room=duty.t_room_C,
            return_dict=True,
            verbose=False,
        )
        assert isinstance(result, dict)
        return result

    result = solve(duty.sign * load_w)
    if (at_floor or lowest_step) and floor_duty(result, duty.sign * load_w) is not None:
        pick = at_lowest_step if lowest_step else solve_at_floor
        result = pick(solve, duty.sign * load_w)
        if result.get("failure_reason", "none") == "none":
            result["capacity_clamped"] = "min"
    if result.get("failure_reason", "none") != "none":
        return None
    cop = float(result.get("cop_sys [-]", float("nan")))
    if not (cop > 0.0):
        return None
    return {
        "cop_sys": cop,
        "cop_basis": SPACE_CONDITIONING_COP_BASIS,
        # Heat of the final indoor air: sensible (the coil's with the fan heat) and, in cooling, latent.
        "q_air_delivered_W": abs(float(result["Q_a_iu_out [W]"]) - float(result["Q_a_iu_in [W]"]))
        + float(result["Q_iu_latent [W]"]),
        "rps": float(result.get("cmp_rpm [rpm]", float("nan"))) / 60.0,
        "q_delivered_W": abs(float(result.get("Q_ref_iu [W]", float("nan")))),
        "e_tot_W": float(result.get("E_tot [W]", float("nan"))),
        "capacity_clamped": result.get("capacity_clamped"),
    } | (
        {
            "capacity_binding": result.get("capacity_binding"),
            "efficiency_extrapolated": bool(result.get("efficiency_extrapolated", False)),
        }
        if sweep_columns
        else {}
    )


def _above_nameplate(q_max_w: float, capacity_w: float) -> list[float]:
    """Request fractions of the nameplate above 1: the grid steps up to the first one clearly above the maximum.

    "Clearly" is :data:`CEILING_MARGIN`: that request is answered at the ceiling on every platform.
    """
    if not (math.isfinite(q_max_w) and q_max_w > 0.0 and capacity_w > 0.0):
        raise ValueError(f"no capacity ceiling to sweep up to: Q_max {q_max_w!r} W, nameplate {capacity_w!r} W")
    fractions = []
    k = 1
    while True:
        fraction = round(1.0 + SWEEP_STEP * k, 2)
        fractions.append(fraction)
        if fraction * capacity_w >= q_max_w * (1.0 + CEILING_MARGIN):
            return fractions
        k += 1


def _on_the_ceiling(request_w: float, q_max_w: float) -> bool:
    """Whether a request lies within :data:`CEILING_MARGIN` of the maximum, where its clamp is platform-dependent."""
    return abs(request_w / q_max_w - 1.0) < CEILING_MARGIN


def sweep() -> pd.DataFrame:
    """Fixed-temperature part-load sweep: both air temperatures held, from the speed floor to the capacity ceiling.

    The ceiling is the top speed's unless another limit binds first (``capacity_binding``). A request below the
    smallest continuous duty is the unit off and has no row; the floor itself is one row, the machine solved at
    that duty (``capacity_clamped == "min"``, :mod:`validation.floor`).
    """
    rows = []
    for capacity_w, refrigerant in CONFIGURATIONS:
        for duty in DUTIES:
            model = AirSourceHeatPump(hp_capacity=capacity_w, ref=refrigerant, **SWEEP_SETTINGS)
            for t_outdoor in duty.sweep_outdoor_C:
                ceiling = model.max_capacity(t_outdoor, duty.t_room_C, mode=duty.name)
                q_max = float(ceiling["Q_max [W]"])
                if ceiling.get("binding") == "infeasible" or not (math.isfinite(q_max) and q_max > 0.0):
                    # No duty has an operating point here, so there is no maximum to divide by: stop rather than
                    # write a curve on an undefined axis.
                    raise RuntimeError(
                        f"{capacity_w / 1000:g} kW {refrigerant} {duty.name} at {t_outdoor} °C: no capacity ceiling "
                        f"(binding {ceiling.get('binding')!r}, Q_max {q_max!r} W)"
                    )
                below_floor = []
                for fraction in (*_above_nameplate(q_max, capacity_w)[::-1], *SWEEP_FRACTIONS):
                    if _on_the_ceiling(capacity_w * fraction, q_max):
                        continue
                    point = _run(model, duty, capacity_w * fraction, t_outdoor, sweep_columns=True)
                    if point is None:
                        below_floor.append(fraction)
                        continue
                    rows.append(
                        {
                            "duty": duty.name,
                            "capacity_kW": capacity_w / 1000.0,
                            "refrigerant": refrigerant,
                            "t_outdoor_C": t_outdoor,
                            "t_room_C": duty.t_room_C,
                            "plr_nameplate": fraction,
                            **point,
                            "q_max_W": q_max,
                            "plr_max": capacity_w * fraction / q_max,
                            "delivered_fraction_of_max": point["q_delivered_W"] / q_max,
                        }
                    )
                if below_floor:
                    # Below the bottom of the range the unit is off (no COP): the curve ends there, the
                    # machine solved at the least the speed floor was found to deliver (validation.floor),
                    # flagged "min".
                    smallest = min(below_floor)
                    point = _run(model, duty, capacity_w * smallest, t_outdoor, sweep_columns=True, at_floor=True)
                    if point is not None:
                        rows.append(
                            {
                                "duty": duty.name,
                                "capacity_kW": capacity_w / 1000.0,
                                "refrigerant": refrigerant,
                                "t_outdoor_C": t_outdoor,
                                "t_room_C": duty.t_room_C,
                                "plr_nameplate": point["q_delivered_W"] / capacity_w,
                                **point,
                                "q_max_W": q_max,
                                "plr_max": point["q_delivered_W"] / q_max,
                                "delivered_fraction_of_max": point["q_delivered_W"] / q_max,
                            }
                        )
    return pd.DataFrame(rows)


def trajectory() -> pd.DataFrame:
    """EN 14825 trajectory: load and outdoor temperature fall together."""
    rows = []
    for capacity_w, refrigerant in CONFIGURATIONS:
        for duty in DUTIES:
            for oversizing in duty.oversizing:
                design_w = capacity_w * oversizing
                model = AirSourceHeatPump(hp_capacity=capacity_w, ref=refrigerant, **TRAJECTORY_SETTINGS)
                for label, t_outdoor, plr in duty.points:
                    point = _run(model, duty, design_w * plr, t_outdoor, lowest_step=True)
                    rows.append(
                        {
                            "duty": duty.name,
                            "capacity_kW": capacity_w / 1000.0,
                            "refrigerant": refrigerant,
                            "oversizing": oversizing,
                            "design_kW": design_w / 1000.0,
                            "point": label,
                            "t_outdoor_C": t_outdoor,
                            "t_room_C": duty.t_room_C,
                            "plr": plr,
                            "q_required_W": design_w * plr,
                            **(point or {"cop_sys": float("nan")}),
                        }
                    )
    return pd.DataFrame(rows)


def reference() -> pd.DataFrame:
    """Declared air-to-air summary, or an empty frame when not extracted yet."""
    if not A2A_SUMMARY.exists():
        return pd.DataFrame()
    return pd.read_csv(A2A_SUMMARY)


def score(points: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    """Score each configuration on what a 19-model reference can support.

    C1 is the shape -- COP rising at every step -- and C3 is the gradient
    against the declared min-max. The level is recorded as a ratio to the
    declared median but deliberately not scored: with 19 models the sample's
    spread is not the population's.

    Both are scored over the **modulating range** only, meaning the run of test
    points from A up to the last one the machine could actually follow. Past
    that the compressor sits on ``rps_min`` and over-delivers, so the reported
    COP belongs to a duty the test point did not ask for and is not the same
    quantity the certificate declares. Scoring it would be scoring the
    modulation limit, not the correlations. The full A-D gradient is still
    written out, marked with where the clamp began.
    """
    rows = []
    labels = ["A", "B", "C", "D"]
    for (duty, capacity, refrigerant, oversizing), group in points.groupby(
        ["duty", "capacity_kW", "refrigerant", "oversizing"], sort=False
    ):
        indexed = group.set_index("point")
        cop = indexed.cop_sys.reindex(labels)
        clamped = indexed.capacity_clamped.reindex(labels).notna()
        usable = bool(cop.notna().all())

        # The modulating range is the leading run of unclamped points.
        last = labels[0]
        for label in labels:
            if clamped.get(label, False):
                break
            last = label

        c1 = bool(usable and cop.is_monotonic_increasing)
        gradient = float(cop["D"] / cop["A"]) if usable else float("nan")
        gradient_mod = float(cop[last] / cop["A"]) if usable else float("nan")

        band = ref[ref.application == duty].set_index("point") if len(ref) else None
        if band is not None and usable:
            grad_lo = float(band.cop_min[last] / band.cop_max["A"])
            grad_hi = float(band.cop_max[last] / band.cop_min["A"])
            c3 = bool(grad_lo <= gradient_mod <= grad_hi)
            level = {label: float(cop[label] / band.cop_median[label]) for label in labels}
        else:
            grad_lo = grad_hi = float("nan")
            c3 = False
            level = dict.fromkeys(labels, float("nan"))

        rows.append(
            {
                "duty": duty,
                "capacity_kW": capacity,
                "refrigerant": refrigerant,
                "oversizing": oversizing,
                "modulating_to": last,
                "n_clamped": int(clamped.sum()),
                "C1_shape": c1,
                "C3_gradient_modulating": c3,
                "gradient_modulating": gradient_mod,
                "gradient_A_to_D": gradient,
                "gradient_declared_min": grad_lo,
                "gradient_declared_max": grad_hi,
                **{f"level_{label}": level[label] for label in labels},
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reuse",
        action="store_true",
        help="re-score the saved sweep and trajectory instead of recomputing them",
    )
    args = parser.parse_args()

    print("Air-to-air part-load behaviour")
    print()

    if args.reuse and OUT_SWEEP.exists() and OUT_POINTS.exists():
        sweep_df = pd.read_csv(OUT_SWEEP)
        print("  (reusing the saved sweep and trajectory)")
    else:
        sweep_df = sweep()
        sweep_df.to_csv(OUT_SWEEP, index=False)
    print(f"  fixed-temperature sweep : {len(sweep_df)} points")
    for duty in DUTIES:
        part = sweep_df[sweep_df.duty == duty.name]
        if part.empty:
            continue
        floor = (part.capacity_clamped == "min").mean() * 100.0
        top = (part.capacity_clamped == "max").mean() * 100.0
        print(
            f"    {duty.name:8s} {len(part):4d} points, {floor:5.1f} % at the speed floor, {top:4.1f} % at the capacity ceiling"
        )
    print()

    if args.reuse and OUT_POINTS.exists():
        points_df = pd.read_csv(OUT_POINTS)
    else:
        points_df = trajectory()
        points_df.to_csv(OUT_POINTS, index=False)
    ref = reference()
    if ref.empty:
        print("  [skip] keymark_a2a_summary.csv not found -- run the extraction first")
        return

    verdict = score(points_df, ref)
    verdict.to_csv(OUT_VERDICT, index=False)

    for duty in DUTIES:
        block = verdict[verdict.duty == duty.name]
        band = ref[ref.application == duty.name].set_index("point")
        n = int(band.n.iloc[0])
        reach = block.modulating_to.mode().iat[0]
        print(f"  EN 14825 {duty.name} -- {len(block)} configurations vs {n} declared models")
        print(f"    modulates down to       : {reach}  ({block.n_clamped.median():.0f} of 4 points clamped)")
        print(f"    C1 shape (rises A->D)   : {int(block.C1_shape.sum())} / {len(block)}")
        print(f"    C3 gradient A->{reach}, scored : {int(block.C3_gradient_modulating.sum())} / {len(block)}")
        print(f"      model  : {block.gradient_modulating.median():.2f}")
        print(
            f"      declared: {band.cop_median[reach] / band.cop_median['A']:.2f}"
            f"  (min-max {block.gradient_declared_min.iloc[0]:.2f}-{block.gradient_declared_max.iloc[0]:.2f})"
        )
        ratios = " / ".join(f"{block[f'level_{label}'].median():.2f}" for label in ("A", "B", "C", "D"))
        print(f"    level vs declared median: {ratios}  (A/B/C/D, not scored)")
        print(
            f"    full A->D gradient      : {block.gradient_A_to_D.median():.2f} (clamped points included, for the record)"
        )
        print()

    print(f"  wrote {OUT_SWEEP.relative_to(REPO_ROOT)}")
    print(f"  wrote {OUT_POINTS.relative_to(REPO_ROOT)}")
    print(f"  wrote {OUT_VERDICT.relative_to(REPO_ROOT)}")
    if not args.reuse:
        from validation import study_provenance

        study_provenance.write(
            PROVENANCE,
            "validation/analysis/ashp_trend.py",
            [OUT_SWEEP, OUT_POINTS, OUT_VERDICT],
            {"sweep": SWEEP_SETTINGS, "trajectory": TRAJECTORY_SETTINGS, "configurations": CONFIGURATIONS},
            "air-to-air part load of the running machine: fixed-temperature sweep and EN 14825 trajectory",
            command="python -m validation.analysis.ashp_trend",
        )


if __name__ == "__main__":
    main()
