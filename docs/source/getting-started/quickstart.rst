===========
Quick start
===========

Trace R32 through an air-source heat pump boiler, then change the tank
heat exchanger. Keep the outdoor air at 5 °C, the tank at 55 °C and
the heating request at 8 kW.

.. container:: setup-command

   **Install TMHP** with :doc:`uv and Python 3.11–3.14 <installation>`.
   Skip this step if you already have the repository and its dependencies.

   .. code-block:: bash

      git clone https://github.com/bet-lab/TMHP.git
      cd TMHP
      uv sync --locked --no-dev

.. _a-single-steady-state-operating-point:

Run the example
===============

Save this as ``first.py`` in the TMHP directory and run ``uv run --no-dev python first.py``.
Temperatures are in °C and heat rates in watts.
The :ref:`R32 thermostat warning <first-cycle-warning>` is expected.

.. include:: first-point.inc

**Expected output**

.. code-block:: text

   Suction 4.50 °C
   Discharge 125.24 °C
   System COP 2.41
   Heat to tank 8.00 kW

R32 leaves the compressor hot enough to heat the tank. The compressor
and outdoor fan draw **3.32 kW** together (``result["E_tot [W]"]`` in watts).
System COP is the heat delivered to the tank divided by that electrical
input. Both rates include the effects of frost and defrost by default.
For compressor power alone, read ``result["E_cmp [W]"]``.
The ratio of tank heat to compressor power is ``result["cop_ref [-]"]``.

.. _first-cycle-states:

Follow the seven refrigerant states
===================================

Read down the rows from compressor suction to discharge, through the
condenser and expansion valve, then back through the evaporator.
The columns give temperature **T** (°C), pressure **P** (MPa), specific
enthalpy **h** (kJ/kg) and specific entropy **s** (kJ/(kg·K)).

.. code-block:: text
   :class: cycle-state-output

   Point          T     P      h     s
   Suction     4.50 0.838 519.86 2.167
   Discharge 125.24 3.884 610.21 2.231
   Cond. vap  59.42 3.884 498.16 1.920
   Cond. liq  59.42 3.884 320.42 1.385
   Valve in   55.50 3.884 309.60 1.353
   Valve out   0.94 0.838 309.60 1.400
   Evap. vap   0.94 0.838 515.47 2.151

The condenser rows mark saturated vapour and saturated liquid. The last
row marks saturated vapour in the evaporator. Across the expansion valve,
pressure falls from **3.884 to 0.838 MPa** while enthalpy stays at
**309.60 kJ/kg**. This is isenthalpic expansion.

.. dropdown:: Print all seven states from the same result

   Append this to ``first.py``. The :doc:`result keys </results/result-keys>`
   include units. Convert Pa to MPa and joules to kilojoules for display.

   .. code-block:: python

      points = {
          "Suction": "cmp_in",
          "Discharge": "cmp_out",
          "Cond. vap": "cond_sat_v",
          "Cond. liq": "cond_sat_l",
          "Valve in": "exp_in",
          "Valve out": "exp_out",
          "Evap. vap": "evap_sat",
      }
      print("Point          T     P      h     s")
      for label, key in points.items():
          t = result[f"T_ref_{key} [°C]"]
          p = result[f"P_ref_{key} [Pa]"]
          h = result[f"h_ref_{key} [J/kg]"]
          s = result[f"s_ref_{key} [J/(kg·K)]"]
          print(
              f"{label:9} {t:6.2f} "
              f"{p / 1e6:.3f} {h / 1e3:.2f} "
              f"{s / 1e3:.3f}"
          )

Check the heat delivered to the tank
------------------------------------

Multiply refrigerant mass flow by the enthalpy drop from compressor
discharge to valve inlet. Append these lines to ``first.py`` to compare
the result with the reported tank heat rate, using unrounded values.

.. code-block:: python

   flow = result["m_dot_ref [kg/s]"]
   h2 = result["h_ref_cmp_out [J/kg]"]
   h3 = result["h_ref_exp_in [J/kg]"]
   tank = result["Q_ref_tank [W]"]
   print(round(flow * (h2 - h3)), "W")
   print(round(tank), "W")

Both lines print **8000 W** here. The :doc:`boiler </models/ashpb>` reports
states for the heating cycle and scales the mass flow to the mean heat
delivered over frosting and defrost.

.. _first-cycle-tuning:

Change the tank heat exchanger
==============================

Lower the tank heat exchanger conductance from about 3,749 to 3,000 W/K.
Append this to ``first.py`` to repeat the 8 kW request with just this change.

.. code-block:: python

   smaller = AirSourceHeatPumpBoiler(
       ref="R32", UA_tank_hx=3_000
   )
   trial = smaller.analyze_steady(
       T0=5, T_tank_w=55, Q_ref_tank=8_000
   )
   temp = trial["T_ref_cmp_out [°C]"]
   trial_cop = trial["cop_sys [-]"]
   print(f"Discharge {temp:.2f} °C")
   print(f"System COP {trial_cop:.2f}")

At lower conductance the exchanger needs a larger temperature difference
to deliver the same heat. Discharge temperature rises to **126.37 °C**
and system COP falls to **2.39**.

.. _first-cycle-warning:

Why you see a warning
=====================

``OperatingLimitWarning`` appears when you create either R32 model.
At rated duty the default heat exchanger needs a 7 K temperature
difference. The compressor's 65 °C condensing limit leaves about 58 °C
for the tank. TMHP shifts the default thermostat range from 60–65 °C
to about **53–58 °C**. With the smaller exchanger it shifts to **52.1–57.1 °C**.

``analyze_steady`` holds the water at the specified 55 °C. At this point
the compressor runs and meets the full request. When you try other
conditions, check ``result["failure_reason"]`` and
``result["capacity_clamped"]`` before comparing efficiencies.
See :doc:`/results/result-keys` for the units and meaning of each output.

By default the result is a dictionary. Pass ``return_dict=False`` to
``analyze_steady`` for a single-row ``pandas.DataFrame`` with the same keys
as column names.

Swapping the refrigerant
========================

Change the refrigerant in the constructor. TMHP recalculates the rated
compressor speed for the new fluid. Any CoolProp pure or pseudo-pure refrigerant whose cycle stays
subcritical works at a suitable :doc:`rating condition </concepts/shared/compressor>`. R744 and
user-defined ``HEOS::`` mixtures are not supported
(:doc:`/concepts/refrigerant-and-coolprop`).

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   AirSourceHeatPumpBoiler(ref="R290")     # propane
   AirSourceHeatPumpBoiler(ref="R410A")
   AirSourceHeatPumpBoiler(ref="R134a")

Next steps
==========

.. container:: next-steps

   :doc:`Run a 24-hour simulation <first-dynamic-simulation>` to follow the tank temperature through a day of hot-water use.

   Reuse the air-source boiler in the :doc:`EnergyPlus plant plugin </integrations/energyplus-python>`
   for steady calls with an EnergyPlus tank. For FMI co-simulation,
   :doc:`export an FMU </integrations/fmu>` that advances its own tank temperature.

   :doc:`Choose a model </models/index>` for a different source or demand and check its :doc:`required inputs <minimal-input>`.

   :doc:`Browse the API </api/index>` for class signatures, subsystems and helpers.
