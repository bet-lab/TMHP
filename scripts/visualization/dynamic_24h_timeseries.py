"""Static companion to the interactive, minute-by-minute R32 tutorial day."""

import sys
from pathlib import Path

import dartwork_mpl as dm
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from tmhp import AirSourceHeatPumpBoiler

# Also support the stand-alone command recorded in figure provenance.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _dmpl_common import COLORS, GRIDLINE, apply_style, finalize, record_figure, static_path  # noqa: E402
from scripts.data import gen_timeseries_data as day_data  # noqa: E402


def simulate() -> tuple[AirSourceHeatPumpBoiler, pd.DataFrame]:
    """Run the explorer's primary scenario for the figure reproducibility check."""
    return day_data.simulate(day_data.tutorial_day())


def daily_totals(df: pd.DataFrame) -> dict:
    """Use the same heat and total electricity as the explorer's daily summary."""
    return day_data.daily_totals(df)


def main() -> None:
    """Draw the shared-axis plot and save the run settings and totals with its provenance."""
    apply_style("report", hashsalt="tmhp.visualization.dynamic-24h")
    day = day_data.tutorial_day()
    model, df = day_data.simulate(day)
    t = df["time [h]"].to_numpy()
    dt = day_data.DT_S / 3600
    lower, upper = model.T_tank_w_lower_bound, model.T_tank_w_upper_bound
    totals = daily_totals(df)

    fig, axes = plt.subplots(4, 1, figsize=dm.figsize("16cm", 0.96), sharex=True)
    draw, tank, power, cop = axes
    draw.fill_between(t, day.draw_m3s * 60_000, color=COLORS["cool"], alpha=0.18)
    draw.plot(t, day.draw_m3s * 60_000, color=COLORS["cool"], linewidth=dm.lw(1))
    draw.set_ylabel("Draw [L/min]")
    draw.set_ylim(0, 0.6)
    draw.set_yticks([0, 0.25, 0.5])

    # Unlike the inputs and powers, the reported tank temperatures are end-of-step values.
    tank.plot(np.r_[0, t + dt], np.r_[day.initial_c, df["T_tank_w [°C]"]], color=COLORS["hot"], linewidth=dm.lw(1))
    for bound in (lower, upper):
        tank.axhline(bound, color=COLORS["ink"], linewidth=0.7, linestyle=(0, (3, 3)))
    tank.set_ylabel("Tank [°C]")
    tank.set_ylim(lower - 0.6, upper + 0.6)
    tank.set_yticks([round(lower), 55, round(upper)])

    for key, label, color in (("Q_ref_tank", "Heat to tank", "hot"), ("E_tot", "Total electric", "accent")):
        power.step(t, df[f"{key} [W]"] / 1_000, where="post", color=COLORS[color], linewidth=1.3, label=label)
    power.set_ylabel("Power [kW]")
    power.set_ylim(-0.6, 17)
    power.set_yticks([0, 5, 10, 15])
    power.legend(loc="upper center", frameon=False, fontsize=dm.fs(-1))

    cop.plot(t + dt, day_data.running_cop(df), color=COLORS["accent"], linewidth=dm.lw(1), label="Cumulative")
    cop.plot(
        t + dt, df["cop_sys [-]"], color=COLORS["load"], linestyle="none", marker=".", markersize=4, label="On cycle"
    )
    cop.set_ylabel("System COP")
    cop.set_ylim(1.65, 3.5)
    cop.set_yticks([2, 2.5, 3])
    cop.set_xlabel("Time of day [h]")
    cop.set_xlim(0, day_data.SIM_HOURS)
    cop.set_xticks(np.arange(0, day_data.SIM_HOURS + 1, 3))
    cop.legend(loc="upper left", frameon=False, ncol=2, fontsize=dm.fs(-1))

    for ax in axes:
        ax.grid(True, alpha=0.25, linewidth=GRIDLINE)

    out = static_path("dynamic_24h_timeseries.svg").with_suffix("")
    finalize(fig, out, margin="3%")
    plt.close(fig)
    record_figure(
        "dynamic_24h_timeseries",
        "scripts/visualization/dynamic_24h_timeseries.py",
        {
            "ref": model.ref,
            "settings": "ASHPB defaults, including frost and defrost",
            "dt_s": day_data.DT_S,
            "T_tank_w_init_C": day.initial_c,
            "T_tank_w_lower_bound": lower,
            "T_tank_w_upper_bound": upper,
            "T_cond_max": model.T_cond_max,
            "draws": "40 L at 07:00 and 60 L at 19:00 (Gaussian widths 0.6 and 0.8 h)",
            "outdoor": "cosine, -3 °C at 05:00 and 13 °C at 17:00",
        },
        "ASHPB tank recovery and cumulative system COP during the tutorial's 100 L day",
        totals,
    )
    print(f"wrote {out}.svg")


if __name__ == "__main__":
    main()
