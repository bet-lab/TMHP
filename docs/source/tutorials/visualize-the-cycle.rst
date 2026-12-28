==========================
Plot the refrigerant cycle
==========================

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

The shaded region contains liquid and vapour. Its left edge is saturated liquid,
its right edge saturated vapour. Filled circles are the connections between the
four components, open circles the points where the refrigerant is saturated.

- **Compression (1 → 2)** raises pressure and enthalpy. The difference
  :math:`h_2-h_1` is the work per kilogram that reaches the refrigerant.
- **Heat rejection (2 → 3)** cools the vapour to saturation, condenses it and
  subcools the liquid before the valve.
- **Expansion (3 → 4)** keeps :math:`h_3=h_4`. At the lower pressure some of the
  liquid flashes into vapour.
- **Heat absorption (4 → 1)** evaporates the remaining liquid at a temperature
  below the source and superheats the vapour.

Choose **Compare with** for a second fluid at the same inputs and axis limits.
Compare pressures, temperatures and *changes* in enthalpy and entropy. The zero
of enthalpy and entropy is a convention of each fluid, so their absolute values
do not compare.

.. dropdown:: What the explorer calculates
   :name: what-the-explorer-calculates

   The explorer reads precomputed steady cycles from
   `the grid solver <https://github.com/bet-lab/TMHP/blob/main/scripts/data/gen_refrigerant_data.py>`_.
   It sets the condenser duty to 14 kW and fixes the heat exchanger conductances
   at 2,500 W/K for the condenser and 2,000 W/K for the evaporator. The condensing
   temperature is 5.6 K above the sink. The evaporating temperature follows from
   the evaporator duty and the source temperature.

   For pressure ratio :math:`r_p=P_2/P_1`, the compressor uses
   :math:`\eta_{\mathrm{ov}}=\max(0.2,0.9-0.02r_p)` and zero shell heat loss.
   The explorer reports the heating COP of the refrigerant,
   :math:`(h_2-h_3)/(h_2-h_1)`, without auxiliary power. The boiler model below
   uses its own compressor maps, heat exchangers and operating limits.

   The grid omits states that fail the solver checks. With R410A and a 65 °C
   sink, for example, the condensing temperature comes within the solver's 1 K
   margin below the critical point. A lower sink temperature gives a solution
   again. **Reproduce these settings in Python** gives code that runs the same
   calculation for the selected fluids from a TMHP checkout.

.. _the-t-s-companion-view:

Plot a solved boiler cycle
==========================

``analyze_steady`` returns the pressure, temperature, enthalpy and entropy of the
same seven states for a complete machine. This one is an ASHPB (air-to-water)
with R32 that delivers 8 kW to a 60 °C tank at 12 °C outdoors.

.. figure:: ../_static/mollier_cycle_R32.svg
    :name: solved-cycle-diagrams
    :alt: Refrigerant cycle of R32 in the ASHPB (air-to-water) on a P–h
        diagram on the left and on a T–s diagram on the right, with the tank
        water at 60 °C and the outdoor air at 12 °C.
    :align: center
    :width: 100%

    The P–h diagram (a) and the T–s diagram (b) of one operating point. In (b)
    compression (1 → 2) leans to the right: losses in the compressor raise the
    entropy, and they are 26 % of the enthalpy rise. Expansion at constant
    enthalpy raises it as well, so point 4 lies to the right of point 3. The
    refrigerant condenses above the tank water and evaporates below the outdoor
    air.

.. dropdown:: The script of the P–h diagram
   :name: the-script

   ``defrost=False`` leaves frost and defrost out, so that the row describes the
   running cycle alone. With R32 the constructor warns that it lowers the
   thermostat of the tank. The steady call sets the tank temperature itself and
   is not affected.

   .. code-block:: python

      import CoolProp.CoolProp as CP
      import matplotlib.pyplot as plt
      import numpy as np

      from tmhp import AirSourceHeatPumpBoiler

      REF = "R32"
      ashpb = AirSourceHeatPumpBoiler(ref=REF, defrost=False)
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

   `scripts/visualization/mollier_cycle_R32.py
   <https://github.com/bet-lab/TMHP/blob/main/scripts/visualization/mollier_cycle_R32.py>`_
   adds the T–s diagram, the lines of the operating point and the markers of the
   figure above. In a TMHP checkout, ``uv run python
   scripts/visualization/mollier_cycle_R32.py`` writes the figure.

Going further
=============

- For another refrigerant, change ``REF`` and run ``analyze_steady`` at the same
  operating point. :doc:`swap-refrigerant` compares four fluids this way.
- To compare operating points, draw the rows of several ``analyze_steady`` calls
  into one diagram.
- :doc:`../api/support/visualization` has ready plotters for P–h, T–h and T–s
  diagrams.
