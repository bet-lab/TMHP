"""Why the air-to-air residuals look the way they do.

The parity harness reports that two Fujitsu units sit well above their
published COP while five Daikin units scatter around theirs. A bias equal to
the error means a systematic cause, and this module separates the causes.

1. **Residual hardware efficiency.** Compared at each machine's own nominal
   heating rating point -- no latent load, no forced maximum output, the
   cleanest comparison available -- Daikin lands 2-7 % high and Fujitsu 24-25 %
   high. That ~20 point gap is real: the two product lines are built to
   different efficiency targets, and a rule written per kilowatt cannot know
   which one it is looking at.

2. **Indoor coil size (cooling half).** Each machine runs at the room humidity
   of its rating point (27/19 degC, and 26.7/19.4 degC for the Fujitsu pair),
   so its coil removes water in the model, as the published sensible heat ratio
   says of every unit but RXM20A (1.00 there). The default indoor conductance
   is proportional to the nameplate; the published sensible heat
   ratios say that of the wall-mounted units is not
   (``validation.indoor_ua_wet_coil``). The Daikin bias at the cooling rating
   point therefore runs with size, from -15 % at 2.0 kW to +18 % at 5.0 kW.

3. **Maximum-capacity tables (heating half).** Fujitsu's heating grid is
   published at maximum capacity -- the machine pinned at full compressor
   speed, where its efficiency is worst. The harness asks the model for that
   same duty and lets it choose a speed, which it meets at around half the
   available range. That is a different operating point, and the comparison
   flatters the model.

The first two are properties of the defaults. The third is a property of the
source document.

Run
---
``uv run python -m validation.analysis.residual_decomposition [--jobs N]``
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from scipy.optimize import brentq

from tmhp import AirSourceHeatPump
from tmhp.reference_state import ReferenceStateError
from validation.parity.spec import room_humidity

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA = REPO_ROOT / "validation" / "data"
OUT_CSV = DATA / "residual_decomposition.csv"

#: Coil duty to nameplate cooling capacity, ``1 + 1/EER``. The component
#: catalogues report conductance per unit of *coil* duty; the machine rule is
#: written against the nameplate, so the band has to be carried across the same
#: way the median was. Quoting the two on different bases -- which an earlier
#: version of this work did -- makes the default look better placed in its own
#: band than it is.
COIL_TO_NAMEPLATE = 1.307


def measured_band(percentiles: tuple[float, float] = (10.0, 90.0)) -> tuple[float, float]:
    """Capacity-divisor band implied by the component catalogues [Q/x]."""
    evap = pd.read_csv(DATA / "en328_evaporator_inversion.csv")
    evap = evap[evap.is_primary] if "is_primary" in evap else evap
    cond = pd.read_csv(DATA / "env327_condenser_inversion.csv")
    ua_over_q_cool = pd.concat([evap.UA_over_Q, cond.UA_over_Q]) * COIL_TO_NAMEPLATE
    lo, hi = ua_over_q_cool.quantile(percentiles[1] / 100.0), ua_over_q_cool.quantile(percentiles[0] / 100.0)
    return 1.0 / lo, 1.0 / hi


@dataclass(frozen=True)
class Nameplate:
    """One machine's published rating points, read from its specification table."""

    unit: str
    manufacturer: str
    refrigerant: str
    cooling_kW: float
    cooling_power_kW: float
    heating_kW: float
    heating_power_kW: float
    indoor_flow_m3_s: float
    #: Indoor dry and wet bulb at the cooling rating point [degC].
    cooling_indoor_C: float
    cooling_indoor_wet_bulb_C: float
    #: Sensible heat ratio at the cooling rating point, from the capacity grid.
    cooling_shr: float

    @property
    def eer(self) -> float:
        return self.cooling_kW / self.cooling_power_kW

    @property
    def cop(self) -> float:
        return self.heating_kW / self.heating_power_kW


#: Nameplate data, transcribed from each manufacturer's specification table.
#: Daikin: RXM-A data book EEDEN24-200 "Technical specifications"; the EER
#: column is printed as "Nominal efficiency EER".
#: Fujitsu: ASUH/AOUH LPAS design & technical manual section 1.
NAMEPLATES = (
    Nameplate("FTXM20A / RXM20A", "Daikin", "R32", 2.00, 0.37, 2.50, 0.50, 10.3 / 60, 27.0, 19.0, 1.00),
    Nameplate("FTXM25A / RXM25A", "Daikin", "R32", 2.50, 0.48, 2.80, 0.56, 11.9 / 60, 27.0, 19.0, 0.98),
    Nameplate("FTXM35A / RXM35A", "Daikin", "R32", 3.50, 0.76, 4.00, 0.88, 12.4 / 60, 27.0, 19.0, 0.82),
    Nameplate("FTXM42A / RXM42A", "Daikin", "R32", 4.20, 1.00, 5.40, 1.29, 13.4 / 60, 27.0, 19.0, 0.74),
    Nameplate("FTXM50A / RXM50A", "Daikin", "R32", 5.00, 1.36, 5.80, 1.40, 14.0 / 60, 27.0, 19.0, 0.69),
    Nameplate("ASUH09LPAS", "Fujitsu", "R410A", 2.64, 0.72, 2.93, 0.74, 700 / 3600, 26.7, 19.4, 0.66),
    Nameplate("ASUH12LPAS", "Fujitsu", "R410A", 3.52, 1.09, 4.10, 1.10, 770 / 3600, 26.7, 19.4, 0.66),
)

#: Rating conditions. Cooling: 35 degC outdoor (AHRI 210/240 and EN 14511
#: agree). Heating: 7 degC outdoor, 20 degC indoor.
COOLING_OUTDOOR_C = 35.0
HEATING_OUTDOOR_C = 7.0
HEATING_INDOOR_C = 20.0


def _model(plate: Nameplate, ua_divisor: float | None = None) -> AirSourceHeatPump:
    kwargs: dict = {
        "hp_capacity": plate.cooling_kW * 1000.0,
        "ref": plate.refrigerant,
        "dV_iu_fan_a_rated": plate.indoor_flow_m3_s,
    }
    if ua_divisor is not None:
        ua_ou = plate.cooling_kW * 1000.0 / ua_divisor
        kwargs["UA_ou_rated"] = ua_ou
        kwargs["UA_iu_rated"] = 0.8 * ua_ou
    return AirSourceHeatPump(**kwargs)


def predicted_cop(plate: Nameplate, mode: str, ua_divisor: float | None = None) -> float:
    try:
        model = _model(plate, ua_divisor)
    except ReferenceStateError:
        # A scanned conductance too small for the machine to exist at its
        # nameplate (the rating point condenses above the compressor envelope
        # or the critical temperature): no prediction, like a failed solve.
        # The machine's own defaults (no divisor) must build.
        if ua_divisor is None:
            raise
        return float("nan")
    if mode == "cooling":
        result = model.analyze_steady(
            Q_r_iu=plate.cooling_kW * 1000.0,
            T0=COOLING_OUTDOOR_C,
            T_a_room=plate.cooling_indoor_C,
            RH_room=room_humidity(plate.cooling_indoor_C, plate.cooling_indoor_wet_bulb_C),
            verbose=False,
        )
    else:
        result = model.analyze_steady(
            Q_r_iu=-plate.heating_kW * 1000.0,
            T0=HEATING_OUTDOOR_C,
            T_a_room=HEATING_INDOOR_C,
            verbose=False,
        )
    assert isinstance(result, dict)
    if result.get("failure_reason", "none") != "none":
        return float("nan")
    return float(result["cop_sys [-]"])


#: Capacity divisors scanned for a bracket, 2.00 .. 16.00.
GRID = tuple(2.0 + 0.25 * i for i in range(57))


def implied_ua_divisor(plate: Nameplate, mode: str = "cooling", grid_cops: list[float] | None = None) -> float:
    """The conductance rule that would reproduce this machine's published COP.

    Not a calibration -- nothing here is written back into a default. It answers
    "if the whole residual were conductance, how much conductance would it be?",
    which is what places each machine against the measured band.

    ``grid_cops`` is :func:`predicted_cop` at every :data:`GRID` divisor, when a
    caller has already computed it (in parallel, :func:`build`); the result is
    the same either way.
    """
    published = plate.eer if mode == "cooling" else plate.cop

    def residual(divisor: float) -> float:
        return predicted_cop(plate, mode, divisor) - published

    # The optimiser fails sporadically at isolated divisors rather than only
    # at the infeasible end, so the bracket is built from the divisors that
    # actually returned a number instead of stopping at the first gap.
    if grid_cops is None:
        samples = [(d, residual(d)) for d in GRID]
    else:
        samples = [(d, cop - published) for d, cop in zip(GRID, grid_cops, strict=True)]
    finite = [(d, r) for d, r in samples if r == r]
    if len(finite) < 2:
        return float("nan")

    bracket = None
    for (d_lo, r_lo), (d_hi, r_hi) in zip(finite, finite[1:], strict=False):
        if r_lo == 0.0:
            return d_lo
        if r_lo * r_hi < 0:
            bracket = (d_lo, d_hi)
            break
    if bracket is None:
        return float("nan")
    try:
        return float(brentq(residual, *bracket, xtol=1e-3))
    except (ValueError, RuntimeError):
        return float("nan")


def _row(plate: Nameplate, grid_cops: list[float] | None = None) -> dict:
    cooling_pred = predicted_cop(plate, "cooling")
    heating_pred = predicted_cop(plate, "heating")
    divisor = implied_ua_divisor(plate, "cooling", grid_cops)
    return {
        "unit": plate.unit,
        "manufacturer": plate.manufacturer,
        "refrigerant": plate.refrigerant,
        "cooling_kW": plate.cooling_kW,
        "nameplate_EER": plate.eer,
        "nameplate_COP": plate.cop,
        "cooling_SHR": plate.cooling_shr,
        "indoor_flow_m3h_per_kW": plate.indoor_flow_m3_s * 3600.0 / plate.cooling_kW,
        "cop_pred_cooling": cooling_pred,
        "cop_pred_heating": heating_pred,
        "bias_cooling_pct": (cooling_pred / plate.eer - 1.0) * 100.0,
        "bias_heating_pct": (heating_pred / plate.cop - 1.0) * 100.0,
        "implied_ua_divisor": divisor,
        "implied_ua_over_q": (1.0 / divisor) if divisor == divisor else float("nan"),
    }


def build(jobs: int = 1) -> pd.DataFrame:
    """One row per machine.

    ``jobs > 1`` spreads the divisor scan (machine x divisor) and then the
    machines over that many processes; every solve is independent, so the rows
    are the same as the serial run's, in the same order.
    """
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            tasks = [(plate, "cooling", divisor) for plate in NAMEPLATES for divisor in GRID]
            cops = list(pool.map(predicted_cop, *zip(*tasks, strict=True)))
            grids = [cops[i * len(GRID) : (i + 1) * len(GRID)] for i in range(len(NAMEPLATES))]
            rows = list(pool.map(_row, NAMEPLATES, grids))
    else:
        rows = [_row(plate) for plate in NAMEPLATES]
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Air-to-air residuals, decomposed")
    parser.add_argument("--jobs", type=int, default=1, help="worker processes (default 1: serial)")
    df = build(parser.parse_args().jobs)
    df.to_csv(OUT_CSV, index=False)

    print("Air-to-air residuals, decomposed")
    print()
    print("1. At each machine's own NOMINAL rating point -- the cleanest comparison")
    print("   available: no latent load in heating, no forced maximum output.")
    print()
    print(f"   {'unit':<20}{'EER':>6}{'COP':>6}{'SHR':>6}{'bias cool':>11}{'bias heat':>11}{'implied UA':>12}")
    for _, r in df.iterrows():
        print(
            f"   {r.unit:<20}{r.nameplate_EER:>6.2f}{r.nameplate_COP:>6.2f}{r.cooling_SHR:>6.2f}"
            f"{r.bias_cooling_pct:>10.1f}%{r.bias_heating_pct:>10.1f}%"
            f"{'  Q/' + format(r.implied_ua_divisor, '.1f'):>12}"
        )
    print()

    by_maker = df.groupby("manufacturer")[["bias_heating_pct", "bias_cooling_pct"]].mean()
    print("   mean bias by manufacturer:")
    print(by_maker.to_string(float_format=lambda v: f"{v:+.1f} %"))
    gap = by_maker.loc["Fujitsu", "bias_heating_pct"] - by_maker.loc["Daikin", "bias_heating_pct"]
    print()
    print(f"   => residual hardware gap, heating rating point: {gap:.0f} percentage points.")
    print("      This is the part the defaults are responsible for. It is real:")
    print("      the two product lines are built to different efficiency targets")
    print("      and a per-kilowatt rule cannot tell which one it is looking at.")
    print()
    print("2. What else is in the harness-wide figures:")
    print("   - cooling: the default indoor conductance is proportional to the")
    print("     nameplate and that of the wall-mounted units is not, so the bias")
    print("     at the rating point runs with the size of the Daikin units.")
    print("   - heating: Fujitsu's published grid is at *maximum* capacity, with")
    print("     the compressor pinned at full speed where its efficiency is")
    print("     worst; the model meets the same duty at about half the range.")
    print()
    lo, hi = measured_band()
    print("3. Where each machine sits against the measured conductance band.")
    print(f"   Nameplate basis, p10-p90 from 1,414 component coils: Q/{lo:.1f} to Q/{hi:.1f}.")
    print(f"   The default Q/5.0 sits inside it: {lo <= 5.0 <= hi}.")
    print()
    resolved = df.dropna(subset=["implied_ua_divisor"])
    for _, r in resolved.iterrows():
        mark = "inside" if lo <= r.implied_ua_divisor <= hi else "OUTSIDE"
        print(f"   {r.unit:<20} Q/{r.implied_ua_divisor:<5.1f} {mark}")
    inside = resolved.implied_ua_divisor.between(lo, hi)
    print(f"   {inside.sum()}/{len(resolved)} inside.")
    unresolved = df[df.implied_ua_divisor.isna()].unit.tolist()
    if unresolved:
        print(f"   No conductance in Q/{GRID[0]:g}-Q/{GRID[-1]:g} reproduces: {', '.join(unresolved)}.")
    print()
    print("   Above the band the machine behaves like one with less coil per kilowatt")
    print("   than 90 % of the component population, and a median default over-predicts it.")
    print()
    print(f"   wrote {OUT_CSV.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
