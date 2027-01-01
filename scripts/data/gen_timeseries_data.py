"""Run the tutorial and high-demand days for the 24-hour explorer and static plot."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from scripts.data._common import write_json
from tmhp import AirSourceHeatPumpBoiler
from tmhp.dhw import summarize_dhw_service

SIM_HOURS = 24
DT_S = 60
HOURS = np.arange(SIM_HOURS * 3600 // DT_S) * DT_S / 3600


@dataclass(frozen=True)
class Day:
    """Inputs to one 24 h ASHPB run, sampled at the start of each minute."""

    initial_c: float
    draw_m3s: np.ndarray
    outdoor_c: np.ndarray


def tutorial_day() -> Day:
    """Reproduce the 40 L morning and 60 L evening draws in the copyable example."""

    def draw(center_h: float, sigma_h: float, volume_m3: float) -> np.ndarray:
        """Normalise the discrete Gaussian to the requested volume in m³."""
        weight = np.exp(-0.5 * ((HOURS - center_h) / sigma_h) ** 2)
        return np.asarray(weight / weight.sum() * (volume_m3 / DT_S))

    return Day(
        initial_c=55.0,
        draw_m3s=draw(7, 0.6, 0.040) + draw(19, 0.8, 0.060),
        outdoor_c=5 - 8 * np.cos(2 * np.pi * (HOURS - 5) / 24),
    )


def _heavy_day() -> Day:
    """Keep the original stress case with peaks of 12 and 8 L/min at 07:00 and 20:00."""
    morning = 12 * np.exp(-0.5 * ((HOURS - 7) / 0.35) ** 2)
    evening = 8 * np.exp(-0.5 * ((HOURS - 20) / 0.55) ** 2)
    return Day(
        initial_c=50.0,
        draw_m3s=(morning + evening) / 60_000,
        outdoor_c=7 + 6 * np.sin((HOURS - 9) * np.pi / 12),
    )


def simulate(day: Day) -> tuple[AirSourceHeatPumpBoiler, pd.DataFrame]:
    """Solve the documented boiler with its default controls, returning the effective bounds and result."""
    boiler = AirSourceHeatPumpBoiler(ref="R32")
    result = boiler.analyze_dynamic(
        simulation_period_sec=SIM_HOURS * 3600,
        dt_s=DT_S,
        T_tank_w_init_C=day.initial_c,
        dhw_usage_schedule=day.draw_m3s,
        T0_schedule=day.outdoor_c,
    )
    return boiler, result


def running_cop(df: pd.DataFrame) -> pd.Series:
    """Ratio of cumulative heat to all electricity at equal steps, missing until power is first drawn."""
    electricity = df["E_tot [W]"].cumsum()
    return df["Q_ref_tank [W]"].cumsum() / electricity.where(electricity > 0)


def daily_totals(df: pd.DataFrame) -> dict:
    """Sum step-average powers into kWh and report the last tank temperature and cumulative COP."""
    to_kwh = DT_S / 3.6e6
    return {
        "Q_ref_tank_kWh": float(df["Q_ref_tank [W]"].sum() * to_kwh),
        "E_cmp_kWh": float(df["E_cmp [W]"].sum() * to_kwh),
        "E_tot_kWh": float(df["E_tot [W]"].sum() * to_kwh),
        "T_tank_w_end_C": float(df["T_tank_w [°C]"].iloc[-1]),
        "hp_on_steps": int(df["hp_is_on"].sum()),
        "cop_sys_day": float(running_cop(df).iloc[-1]),
    }


def reduced_duty_minutes(df: pd.DataFrame) -> float:
    """Minutes the compressor runs below the duty asked for, whichever limit holds it.

    A step that charges on at the condensing limit starts at the full duty and gives the part run on the limit.
    Every other step a limit holds runs at one duty, so its whole run counts. That includes a step on the
    condensing limit whose charge at a reduced duty is withheld.
    """
    part = df["reduced_duty_fraction [-]"]
    one_duty = (df["capacity_clamped"] == "max") & (part == 0.0)
    fraction = part.sum() + df["runtime_fraction [-]"].where(one_duty).sum()
    return float(fraction) * DT_S / 60


def _export_day(day: Day) -> dict:
    """Convert each result row to display units, retaining missing COPs as JSON nulls."""
    boiler, df = simulate(day)
    limits = df.attrs["operating_limits"]
    service = summarize_dhw_service(df, DT_S)
    rows = pd.DataFrame(
        {
            "t_min": (df["time [s]"] / 60).astype(int),
            "draw_lpm": day.draw_m3s * 60_000,
            "t_amb_c": day.outdoor_c,
            "t_tank_c": df["T_tank_w [°C]"],
            "q_demand_kw": df["Q_dhw_request [W]"] / 1_000,
            "q_unmet_kw": df["Q_dhw_unmet [W]"] / 1_000,
            "run": df["runtime_fraction [-]"],
            "q_heat_kw": df["Q_ref_tank [W]"] / 1_000,
            "p_cmp_kw": df["E_cmp [W]"] / 1_000,
            "p_total_kw": df["E_tot [W]"] / 1_000,
            "cop": df["cop_sys [-]"],
            "cop_running": running_cop(df),
            "limit": df["capacity_binding"].where(df["capacity_clamped"] == "max"),
            "failure": df["failure_reason"].where(df["failure_reason"] != "none"),
        }
    ).round(6)
    series = rows.astype(object).where(rows.notna(), None).to_dict(orient="records")
    for row in series:
        for event in ("limit", "failure"):
            if row[event] is None:
                del row[event]
    return {
        "step_min": DT_S // 60,
        "refrigerant": boiler.ref,
        "initial_c": day.initial_c,
        "lower_c": boiler.T_tank_w_lower_bound,
        "upper_c": boiler.T_tank_w_upper_bound,
        "volume_l": round(float(day.draw_m3s.sum()) * DT_S * 1_000, 6),
        "starts": int(df["hp_starts [-]"].sum()),
        "limited_min": round(reduced_duty_minutes(df), 1),
        "off_steps": limits["off_steps [-]"],
        "unmet_kwh": service["Q_dhw_unmet [kWh]"],
        "totals": daily_totals(df),
        "series": series,
    }


def build_timeseries() -> dict:
    """Keep the tutorial series at the top level and add a second, independently solved day."""
    return {**_export_day(tutorial_day()), "heavy": _export_day(_heavy_day())}


def main() -> None:
    """Replace the explorer data only after both simulations have completed."""
    write_json("timeseries-24h.json", build_timeseries())


if __name__ == "__main__":
    main()
