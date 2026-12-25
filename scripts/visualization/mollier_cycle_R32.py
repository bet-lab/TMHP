"""Two-panel R32 refrigerant-cycle diagram embedded in the docs tutorial.

Panel (a) is the P-h chart; panel (b) is the T-s companion. Both share
the seven cycle nodes returned by ``analyze_steady`` at a realistic DHW
operating point (``T_tank_w = 60 °C``, ``T0 = 12 °C``, ``Q_ref_tank =
8 kW``).

Rendered through the ``scientific`` dartwork-mpl preset for typography
and palette consistency with the rest of the docs gallery.
"""

from __future__ import annotations

from pathlib import Path

import CoolProp.CoolProp as CP
import dartwork_mpl as dm
import matplotlib.pyplot as plt
import numpy as np
from _dmpl_common import COLORS, GRIDLINE, TEXT_COLORS, apply_style, finalize, record_figure, static_path

from tmhp import AirSourceHeatPumpBoiler

REF = "R32"
T_TANK_W = 60.0  # °C
T0 = 12.0  # °C
Q_COND = 8_000  # W

#: The cycle at this point, nothing averaged over it: no frost or defrost
#: (not a cycle state).
CYCLE_SETTINGS: dict = {"defrost": False}

OUTPUT_STEM: Path = static_path("mollier_cycle_R32.svg").with_suffix("")


def _saturation_envelope(refrigerant: str) -> dict[str, np.ndarray]:
    """Saturated liquid and vapour up to the critical point: h [kJ/kg], s [kJ/(kg·K)], p [kPa] and T [°C]."""
    T_crit = CP.PropsSI("Tcrit", refrigerant)
    T_grid = np.linspace(220.0, T_crit - 0.05, 200)
    curves = {
        f"{name}_{phase}": np.array([CP.PropsSI(key, "T", T, "Q", quality, refrigerant) for T in T_grid]) / 1_000
        for name, key in (("h", "H"), ("s", "S"))
        for phase, quality in (("liq", 0), ("vap", 1))
    }
    for name in ("h", "s"):
        top = 0.5 * (curves[f"{name}_liq"][-1] + curves[f"{name}_vap"][-1])
        for phase in ("liq", "vap"):
            curves[f"{name}_{phase}"] = np.append(curves[f"{name}_{phase}"], top)
    p_sat = [CP.PropsSI("P", "T", T, "Q", 0, refrigerant) for T in T_grid]
    curves["p"] = np.append(p_sat, CP.PropsSI("Pcrit", refrigerant)) / 1_000
    curves["T"] = np.append(T_grid, T_crit) - 273.15
    return curves


def _cycle_nodes_ph(r: dict[str, float]) -> dict[str, tuple[float, float]]:
    def hp(h_key: str, p_key: str) -> tuple[float, float]:
        return r[h_key] / 1_000, r[p_key] / 1_000

    return {
        "1*": hp("h_ref_evap_sat [J/kg]", "P_ref_evap_sat [Pa]"),
        "1": hp("h_ref_cmp_in [J/kg]", "P_ref_cmp_in [Pa]"),
        "2": hp("h_ref_cmp_out [J/kg]", "P_ref_cmp_out [Pa]"),
        "2*": hp("h_ref_cond_sat_v [J/kg]", "P_ref_cond_sat_v [Pa]"),
        "3*": hp("h_ref_cond_sat_l [J/kg]", "P_ref_cond_sat_l [Pa]"),
        "3": hp("h_ref_exp_in [J/kg]", "P_ref_exp_in [Pa]"),
        "4": hp("h_ref_exp_out [J/kg]", "P_ref_exp_out [Pa]"),
    }


def _cycle_nodes_ts(r: dict[str, float]) -> dict[str, tuple[float, float]]:
    def st(s_key: str, t_key: str) -> tuple[float, float]:
        return r[s_key] / 1_000, r[t_key]

    return {
        "1*": st("s_ref_evap_sat [J/(kg·K)]", "T_ref_evap_sat [°C]"),
        "1": st("s_ref_cmp_in [J/(kg·K)]", "T_ref_cmp_in [°C]"),
        "2": st("s_ref_cmp_out [J/(kg·K)]", "T_ref_cmp_out [°C]"),
        "2*": st("s_ref_cond_sat_v [J/(kg·K)]", "T_ref_cond_sat_v [°C]"),
        "3*": st("s_ref_cond_sat_l [J/(kg·K)]", "T_ref_cond_sat_l [°C]"),
        "3": st("s_ref_exp_in [J/(kg·K)]", "T_ref_exp_in [°C]"),
        "4": st("s_ref_exp_out [J/(kg·K)]", "T_ref_exp_out [°C]"),
    }


CYCLE_PATH = ["1*", "1", "2", "2*", "3*", "3", "4", "1*"]
CLOSED_NODES = ["1", "2", "3", "4"]
OPEN_NODES = ["1*", "2*", "3*"]


def _draw_envelope(ax, x_liq, x_vap, y_sat) -> None:
    ax.plot(x_liq, y_sat, color=COLORS["cool"], linewidth=dm.lw(1), label="Sat. liquid")
    ax.plot(x_vap, y_sat, color=COLORS["hot"], linewidth=dm.lw(1), label="Sat. vapor")


def _draw_cycle(ax, pts: dict[str, tuple[float, float]], label_offsets: dict[str, tuple[int, int, str, str]]) -> None:
    xs = [pts[k][0] for k in CYCLE_PATH]
    ys = [pts[k][1] for k in CYCLE_PATH]

    ax.plot(xs, ys, color=COLORS["ink"], linewidth=dm.lw(0), linestyle=(0, (2, 2)), zorder=2, label="Ref. cycle")

    for k in OPEN_NODES:
        x, y = pts[k]
        ax.plot(
            x,
            y,
            marker="o",
            markersize=4,
            markerfacecolor="white",
            markeredgecolor=COLORS["ink"],
            markeredgewidth=dm.lw(0),
            linestyle="None",
            zorder=3,
        )

    for k in CLOSED_NODES:
        x, y = pts[k]
        ax.plot(
            x,
            y,
            marker="o",
            markersize=4,
            markerfacecolor=COLORS["ink"],
            markeredgecolor=COLORS["ink"],
            linestyle="None",
            zorder=3,
        )
        dx, dy, ha, va = label_offsets[k]
        ax.annotate(
            k,
            (x, y),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=ha,
            va=va,
            fontsize=dm.fs(0),
            color=COLORS["ink"],
        )


def main() -> None:
    apply_style("report", hashsalt="tmhp.visualization.mollier-cycle-r32")

    ashpb = AirSourceHeatPumpBoiler(ref=REF, **CYCLE_SETTINGS)
    result = ashpb.analyze_steady(T_tank_w=T_TANK_W, T0=T0, Q_ref_tank=Q_COND)
    assert isinstance(result, dict)

    pts_ph = _cycle_nodes_ph(result)
    pts_ts = _cycle_nodes_ts(result)
    dome = _saturation_envelope(REF)

    # Two-panel layout: 17 cm column-pair, 5:2 aspect keeps each panel
    # ~8 cm wide × 6 cm tall.
    fig, (ax_ph, ax_ts) = plt.subplots(1, 2, figsize=dm.figsize("17.4cm", 0.407))
    _panels: list = []

    # --- Panel (a): P-h --------------------------------------------------
    _draw_envelope(ax_ph, dome["h_liq"], dome["h_vap"], dome["p"])
    _draw_cycle(
        ax_ph,
        pts_ph,
        label_offsets={
            "1": (5, -3, "left", "top"),
            "2": (0, 5, "center", "bottom"),
            "3": (-4, 3, "right", "bottom"),
            "4": (-4, -3, "right", "top"),
        },
    )
    ax_ph.set_yscale("log")
    ax_ph.set_xlim(0, 700)
    ax_ph.set_ylim(1e2, 1e4)
    ax_ph.set_xlabel("Enthalpy [kJ/kg]")
    ax_ph.set_ylabel("Pressure [kPa]")
    ax_ph.legend(loc="upper left", frameon=False, ncol=3, bbox_to_anchor=(0.06, 1.0), fontsize=dm.fs(-1))
    ax_ph.grid(True, which="both", alpha=0.25, linewidth=GRIDLINE)
    _panels.append((ax_ph, "a"))

    # --- Panel (b): T-s --------------------------------------------------
    _draw_envelope(ax_ts, dome["s_liq"], dome["s_vap"], dome["T"])
    _draw_cycle(
        ax_ts,
        pts_ts,
        label_offsets={
            "1": (6, 3, "left", "bottom"),
            "2": (6, 0, "left", "center"),
            "3": (-4, 3, "right", "bottom"),
            "4": (-4, -3, "right", "top"),
        },
    )
    # Each name stands where no curve crosses it.
    for temperature, name, color, x in ((T_TANK_W, "Tank water", "hot", 0.83), (T0, "Outdoor air", "warm", 1.5)):
        ax_ts.axhline(temperature, color=COLORS[color], linewidth=dm.lw(0), linestyle=(0, (3, 3)), alpha=0.9)
        ax_ts.text(x, temperature + 3, f"{name}: {temperature:.0f} °C", color=TEXT_COLORS[color], fontsize=dm.fs(-1))
    ax_ts.set_xlim(0.8, 2.4)
    ax_ts.set_ylim(-20, 160)
    ax_ts.set_xlabel("Entropy [kJ/(kg·K)]")
    ax_ts.set_ylabel("Temperature [°C]")
    ax_ts.legend(loc="upper left", frameon=False, ncol=3, bbox_to_anchor=(0.06, 1.0), fontsize=dm.fs(-1))
    ax_ts.grid(True, which="both", alpha=0.25, linewidth=GRIDLINE)
    _panels.append((ax_ts, "b"))

    dm.label_axes([a for a, _ in _panels], labels=[l for _, l in _panels])
    finalize(fig, OUTPUT_STEM)
    record_figure(
        "mollier_cycle_R32",
        "scripts/visualization/mollier_cycle_R32.py",
        {"ref": REF, **CYCLE_SETTINGS},
        f"R32 cycle nodes at T_tank_w {T_TANK_W} °C, T0 {T0} °C, {Q_COND} W",
        {
            k: result.get(k)
            for k in [
                "cop_sys [-]",
                "E_cmp [W]",
                "Q_ref_tank [W]",
                "T_ref_evap_sat [°C]",
                "T_ref_cond_sat_v [°C]",
                "T_ref_cmp_out [°C]",
            ]
        },
    )
    print(f"wrote {OUTPUT_STEM}.svg")


if __name__ == "__main__":
    main()
