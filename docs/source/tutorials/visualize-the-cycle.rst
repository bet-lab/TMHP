=============================
Visualize thermodynamic cycle
=============================

Follow the refrigerant through a compressor, condenser, expansion
valve and evaporator. A pressure–enthalpy (P–h) diagram shows where
work enters the cycle. Switching to temperature–enthalpy (T–h) or
temperature–entropy (T–s) keeps the same state points in view.

.. _cycle-explorer:

Explore the cycle
=================

Select **Expansion valve** on the P–h plot. The highlighted line
runs straight down because the refrigerant loses pressure at constant
enthalpy. Switch to **T–s** and compare points 3 and 4. Entropy rises
even though the temperature falls.

.. raw:: html
   :file: ../_static/html/cycle_widget.html

How to read it
==============

The shaded region contains liquid and vapour. Its left edge marks
saturated liquid and its right edge saturated vapour. Open circles
mark saturation states. Filled circles mark the four component
connections.

- **Compression (1 → 2)** raises pressure and enthalpy. The difference
  :math:`h_2-h_1` is the work per kilogram reaching the refrigerant.
- **Heat rejection (2 → 3)** cools the vapour to saturation at 2′,
  condenses it to liquid at 3′ and subcools it before the valve.
- **Expansion (3 → 4)** keeps :math:`h_3=h_4`. At the lower pressure
  some of the liquid flashes into vapour.
- **Heat absorption (4 → 1)** evaporates the remaining liquid at a
  temperature below the source. The vapour reaches saturation at 1′
  and then superheats before entering the compressor.

Choose **Compare with** for a second fluid at the same inputs and
axis limits. Compare pressure, temperature and *changes* in enthalpy
and entropy. Absolute enthalpy and entropy depend on the fluid's
reference state.

What the explorer calculates
----------------------------

The explorer reads precomputed, steady-state cycles from
`the grid solver <https://github.com/bet-lab/TMHP/blob/main/scripts/data/gen_refrigerant_data.py>`_.
It sets the condenser duty to 14 kW and fixes the heat exchanger
conductances at 2,500 W/K for the condenser and 2,000 W/K for the
evaporator. The condensing temperature is 5.6 K above the sink.
The evaporating temperature follows from the evaporator duty and
the source temperature.

For pressure ratio :math:`r_p=P_2/P_1`, the compressor uses
:math:`\eta_{\mathrm{ov}}=\max(0.2,0.9-0.02r_p)` and zero shell heat loss.
The explorer reports the refrigerant-side heating COP,
:math:`(h_2-h_3)/(h_2-h_1)`, using rounded state values. System COP
also accounts for auxiliary power. The complete boiler model below
uses its own compressor maps, heat exchangers and operating limits.

The grid omits states that fail the solver checks. For example, with
R410A and a 65 °C sink the condensing temperature falls within the
solver's 1 K margin below the critical point. Lower the sink temperature
to recover a solution. **Reproduce these settings in Python** gives
you code to run the same calculation for the selected fluids from a TMHP checkout.

Plot a solved boiler cycle
==========================

For a separate 8 kW operating point, call
``AirSourceHeatPumpBoiler.analyze_steady`` with R32, outdoor air at
12 °C and a 60 °C tank. Disable cycling and defrost to examine the
running cycle. The two panels below share the same seven states.

With R32 the constructor may warn about the default tank thermostat
limits. This steady call sets the tank temperature directly. It does
not ask the thermostat to heat the tank to 60 °C.

.. figure:: ../_static/mollier_cycle_R32.svg
    :alt: Two-panel refrigerant-cycle diagram for R32 through the
        ASHPB reference boundary at T_tank = 60 °C, T_0 = 12 °C,
        Q_cond = 8 kW. Panel (a) shows the cycle on a P–h chart,
        panel (b) on a T–h chart with horizontal reference lines
        marking the tank-water and outdoor-air temperatures.
    :align: center
    :width: 100%

    R32 refrigerant cycle through the ASHPB reference boundary at a
    realistic DHW operating point —
    :math:`T_{\mathrm{tank}}=60\,^{\circ}\mathrm{C}`,
    :math:`T_{0}=12\,^{\circ}\mathrm{C}`,
    :math:`\dot{Q}_{\mathrm{cond}}=8\,\mathrm{kW}`.
    Filled circles are the four cycle states (cmp,in / cmp,out /
    exp,in / exp,out). Open circles mark the saturation-envelope
    crossings. Panel (b) overlays the tank-water and outdoor-air
    temperatures as the heat-sink and heat-source references.

The T-s companion view
======================

.. figure:: ../_static/mollier_ts_R32.svg
    :alt: Temperature-entropy diagram for the same R32 cycle, with
        the saturation dome and the four cycle nodes.
    :align: center
    :width: 100%

    Same cycle, plotted on a T-s plane. Compression (1→2) is a
    near-vertical climb (the cycle is close to isentropic), while
    isenthalpic expansion (3→4) generates entropy and sits visibly to
    the right of point 3 on the saturation dome.

The script
==========

The complete script lives at
`scripts/visualization/mollier_cycle_R32.py
<https://github.com/bet-lab/TMHP/blob/main/scripts/visualization/mollier_cycle_R32.py>`_.
The core is a saturation-envelope sweep via CoolProp for each panel
plus a dashed connector through the seven cycle points returned by
``analyze_steady``:

.. code-block:: python

   import CoolProp.CoolProp as CP
   import matplotlib.pyplot as plt
   import numpy as np

   from tmhp import AirSourceHeatPumpBoiler

   REF = "R32"
   ashpb = AirSourceHeatPumpBoiler(ref=REF, Cd_cycling=None, defrost=False)
   r = ashpb.analyze_steady(T_tank_w=60.0, T0=12.0, Q_ref_tank=8_000.0)

   # Saturation envelope for the P-h panel (kJ/kg, kPa).
   T_crit = CP.PropsSI("Tcrit", REF)
   T_grid = np.linspace(220.0, T_crit - 0.5, 200)
   h_liq = np.array([CP.PropsSI("H", "T", T, "Q", 0, REF) for T in T_grid]) / 1_000
   h_vap = np.array([CP.PropsSI("H", "T", T, "Q", 1, REF) for T in T_grid]) / 1_000
   p_sat = np.array([CP.PropsSI("P", "T", T, "Q", 0, REF) for T in T_grid]) / 1_000

   def hp(h_key, p_key):
       return r[h_key] / 1_000, r[p_key] / 1_000

   pts = {
       "1*": hp("h_ref_evap_sat [J/kg]",   "P_ref_evap_sat [Pa]"),
       "1":  hp("h_ref_cmp_in [J/kg]",     "P_ref_cmp_in [Pa]"),
       "2":  hp("h_ref_cmp_out [J/kg]",    "P_ref_cmp_out [Pa]"),
       "2*": hp("h_ref_cond_sat_v [J/kg]", "P_ref_cond_sat_v [Pa]"),
       "3*": hp("h_ref_cond_sat_l [J/kg]", "P_ref_cond_sat_l [Pa]"),
       "3":  hp("h_ref_exp_in [J/kg]",     "P_ref_exp_in [Pa]"),
       "4":  hp("h_ref_exp_out [J/kg]",    "P_ref_exp_out [Pa]"),
   }

   fig, ax = plt.subplots(figsize=(7.2, 5.0))
   ax.plot(h_liq, p_sat, label="Sat. liquid")
   ax.plot(h_vap, p_sat, label="Sat. vapor")

   path = ["1*", "1", "2", "2*", "3*", "3", "4", "1*"]
   xs = [pts[p][0] for p in path]
   ys = [pts[p][1] for p in path]
   ax.plot(xs, ys, marker="o", linestyle=":", label="Ref. cycle")

   ax.set_yscale("log")
   ax.set_xlabel("Enthalpy [kJ/kg]")
   ax.set_ylabel("Pressure [kPa]")
   ax.legend()
   plt.show()

The full script in the repo extends this minimal core with the T–h
panel, the operating-condition reference lines, and the open / filled
marker convention used in the figure above.

Run both scripts from the repository root to regenerate the figures.

.. code-block:: bash

   uv sync --locked
   uv run python scripts/visualization/mollier_cycle_R32.py
   uv run python scripts/visualization/mollier_ts_R32.py

The script pins ``mpl.rcParams["svg.hashsalt"]`` so the resulting SVG
is byte-identical across runs — the same convention used by the validation
figures in ``scripts/validation/``.

Going further
=============

- **Other refrigerants** — change ``REF`` (and re-run
  ``analyze_steady`` with the same operating point) to compare
  cycle shapes across R290, R410A, R134a, etc.
- **Other diagrams** — the library also ships a ``mollier_diagram``
  module with T–h, P–h, and T–s plotters in
  :doc:`../api/support/visualization`. These are styled with
  `dartwork-mpl <https://github.com/dartworklabs/dartwork-mpl>`_,
  a thin matplotlib utility layer that is pulled in automatically
  by ``uv sync``.
- **Multi-point overlays** — pass several ``analyze_steady``
  results to the same figure to compare cycles at different
  outdoor temperatures or different LWT set-points.
