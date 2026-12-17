"""Pressure–enthalpy diagrams for the four ASHPB cases in the refrigerant tutorial.

The paths describe running states. System COP includes the boiler's default
frost and defrost corrections at 5 °C outdoor air, 55 °C tank water and 8 kW.
"""

import sys
from pathlib import Path

import CoolProp.CoolProp as CP
import dartwork_mpl as dm
import matplotlib.pyplot as plt
import numpy as np

from tmhp import AirSourceHeatPumpBoiler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _dmpl_common import COLORS, GRIDLINE, apply_style, finalize, record_figure, static_path  # noqa: E402

REFRIGERANTS = ("R32", "R290", "R410A", "R134a")
T_TANK_W = 55.0
T0 = 5.0
Q_COND = 8_000

# The tutorial supplies only the refrigerant. The reproducibility check reads
# this mapping to construct exactly the same boiler as the figure.
CYCLE_SETTINGS: dict = {}


def _envelope(refrigerant: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate both saturation branches at common pressures, including the R410A glide."""
    p_crit = CP.PropsSI("Pcrit", refrigerant)
    pressure = np.geomspace(1e5, p_crit * (1 - 1e-8), 300)
    h_liq = CP.PropsSI("H", "P", pressure, "Q", 0, refrigerant)
    h_vap = CP.PropsSI("H", "P", pressure, "Q", 1, refrigerant)
    if not np.isfinite([h_liq, h_vap]).all():
        raise ValueError(f"Non-finite saturation branch for {refrigerant}")
    return h_liq / 1_000, h_vap / 1_000, pressure / 1e6


CYCLE_PATH = ["1*", "1", "2", "2*", "3*", "3", "4", "1*"]


def _cycle_points(result: dict) -> dict[str, tuple[float, float]]:
    """Return the seven state points as (enthalpy in kJ/kg, absolute pressure in MPa)."""

    def hp(h: str, p: str) -> tuple[float, float]:
        """Read an enthalpy and pressure from a converged ASHPB state."""
        return result[h] / 1_000, result[p] / 1e6

    return {
        "1*": hp("h_ref_evap_sat [J/kg]", "P_ref_evap_sat [Pa]"),
        "1": hp("h_ref_cmp_in [J/kg]", "P_ref_cmp_in [Pa]"),
        "2": hp("h_ref_cmp_out [J/kg]", "P_ref_cmp_out [Pa]"),
        "2*": hp("h_ref_cond_sat_v [J/kg]", "P_ref_cond_sat_v [Pa]"),
        "3*": hp("h_ref_cond_sat_l [J/kg]", "P_ref_cond_sat_l [Pa]"),
        "3": hp("h_ref_exp_in [J/kg]", "P_ref_exp_in [Pa]"),
        "4": hp("h_ref_exp_out [J/kg]", "P_ref_exp_out [Pa]"),
    }


def main() -> None:
    """Save four common-scale panels and the corresponding solver outputs."""
    apply_style("report", hashsalt="tmhp.visualization.refrigerant-compare-ph")

    fig, axes = plt.subplots(
        2,
        2,
        figsize=dm.figsize("17cm", 0.86),
        sharex=True,
        sharey=True,
    )

    recorded: dict = {}
    for ax, ref in zip(axes.flat, REFRIGERANTS, strict=True):
        h_liq, h_vap, p_sat = _envelope(ref)
        ax.plot(h_liq, p_sat, color=COLORS["cool"], linewidth=dm.lw(1))
        ax.plot(h_vap, p_sat, color=COLORS["hot"], linewidth=dm.lw(1))

        ashpb = AirSourceHeatPumpBoiler(ref=ref, **CYCLE_SETTINGS)
        res = ashpb.analyze_steady(T_tank_w=T_TANK_W, T0=T0, Q_ref_tank=Q_COND)
        if not isinstance(res, dict) or res["failure_reason"] != "none" or not res["hp_is_on"]:
            raise ValueError(f"No running state at the tutorial operating point for {ref}")
        pts = _cycle_points(res)

        xs = [pts[k][0] for k in CYCLE_PATH]
        ys = [pts[k][1] for k in CYCLE_PATH]
        ax.plot(xs, ys, color=COLORS["ink"], linewidth=dm.lw(0), linestyle=(0, (2, 2)))
        # Mark cmp,out + exp,out so the reader can pick out the high
        # / low pressure plateaus without label clutter.
        for key in ("1", "2", "3", "4"):
            x, y = pts[key]
            ax.plot(
                x,
                y,
                marker="o",
                markersize=3,
                markerfacecolor=COLORS["ink"],
                markeredgecolor=COLORS["ink"],
                linestyle="None",
            )

        cop = float(res.get("cop_sys [-]", float("nan")))
        recorded[ref] = {
            k: res.get(k)
            for k in [
                "cop_sys [-]",
                "E_cmp [W]",
                "E_tot [W]",
                "defrost_fraction [-]",
                "P_ref_evap_sat [Pa]",
                "P_ref_cond_sat_v [Pa]",
                "Q_ref_tank [W]",
                "T_ref_evap_sat [°C]",
                "T_ref_cond_sat_v [°C]",
                "T_ref_cmp_out [°C]",
            ]
        }
        ax.set_title(f"{ref}   ·   System COP {cop:.2f}", fontsize=dm.fs(0))
        ax.set_yscale("log")
        ax.set_xlim(50, 750)
        ax.set_xticks([100, 300, 500, 700])
        ax.set_ylim(0.1, 10)
        ax.set_yticks([0.1, 0.3, 1, 3, 10], labels=["0.1", "0.3", "1", "3", "10"])
        ax.minorticks_off()
        ax.grid(True, which="both", alpha=0.25, linewidth=GRIDLINE)

    for ax in axes[:, 0]:
        ax.set_ylabel("Pressure [MPa]")
    for ax in axes[-1]:
        ax.set_xlabel("Enthalpy [kJ/kg]")

    # Single-column legend tucked into the lower-right of the rightmost
    # panel (R134a) — that quadrant is in the superheated-vapor region
    # so it sits clear of the dome and the cycle path.
    (h_liq_handle,) = axes[-1, -1].plot([], [], color=COLORS["cool"], linewidth=dm.lw(1), label="Sat. liquid")
    (h_vap_handle,) = axes[-1, -1].plot([], [], color=COLORS["hot"], linewidth=dm.lw(1), label="Sat. vapor")
    (h_cyc_handle,) = axes[-1, -1].plot(
        [], [], color=COLORS["ink"], linewidth=dm.lw(0), linestyle=(0, (2, 2)), label="Ref. cycle"
    )
    axes[-1, -1].legend(
        handles=[h_liq_handle, h_vap_handle, h_cyc_handle],
        loc="lower right",
        frameon=False,
        fontsize=dm.fs(-2),
    )

    out = static_path("refrigerant_compare_ph.svg").with_suffix("")
    finalize(fig, out, margin="3%")
    plt.close(fig)
    record_figure(
        "refrigerant_compare_ph",
        "scripts/visualization/refrigerant_compare_ph.py",
        {
            "refrigerants": REFRIGERANTS,
            "T0": T0,
            "T_tank_w": T_TANK_W,
            "Q_ref_tank": Q_COND,
            "settings": "ASHPB defaults, including frost and defrost",
        },
        f"the cycle of each refrigerant at T_tank_w {T_TANK_W} °C, T0 {T0} °C, {Q_COND} W",
        recorded,
    )
    print(f"wrote {out}.svg")


if __name__ == "__main__":
    main()
