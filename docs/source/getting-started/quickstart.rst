===========
Quick start
===========

Trace R290 through an ASHPB (air-to-water), then change the tank
heat exchanger. Keep the outdoor air at 5 °C, the tank at 55 °C and
the heating request at 8 kW.

.. container:: setup-command

   **Install TMHP** with :doc:`uv and Python 3.12–3.14 <installation>`.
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

.. include:: first-point.inc

**Expected output**

.. code-block:: text

   Suction 4.50 °C
   Discharge 81.14 °C
   System COP 2.41
   Heat to tank 8.00 kW

R290 leaves the compressor hot enough to heat the tank. The compressor
and outdoor fan draw **3.32 kW** together (``result["E_tot [W]"]`` in watts).
System COP is the heat delivered to the tank divided by that electrical
input. Both rates include the effects of frost and defrost by default.
For compressor power alone, read ``result["E_cmp [W]"]``.
The ratio of tank heat to compressor power is ``result["cop_ref [-]"]``.

``analyze_steady`` holds the water at the specified 55 °C. At this point
the compressor runs and meets the full request. When you try other
conditions, check ``result["failure_reason"]`` and
``result["capacity_clamped"]`` before comparing efficiencies.
See :doc:`/results/result-keys` for the units and meaning of each output.

By default the result is a dictionary. Pass ``return_dict=False`` to
``analyze_steady`` for a single-row ``pandas.DataFrame`` with the same keys
as column names.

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
   Suction     4.50 0.467 583.00 2.404
   Discharge  81.14 2.097 682.45 2.483
   Cond. vap  59.55 2.097 627.15 2.322
   Cond. liq  59.55 2.097 366.69 1.539
   Valve in   55.50 2.097 353.50 1.499
   Valve out  -0.50 0.467 353.50 1.563
   Evap. vap  -0.50 0.467 574.31 2.373

.. drawing:: first-cycle
   :name: first-cycle-drawing
   :alt: Pressure against specific enthalpy. The compressor takes the refrigerant from Suction to Discharge at the high pressure. In the condenser it cools to Cond. vap, condenses to Cond. liq and leaves as subcooled liquid at Valve in. The expansion valve takes it straight down to Valve out at the low pressure, and the evaporator through Evap. vap back to Suction.

   The seven rows on the cycle, to scale, with the pressure on a logarithmic axis.
   The dashed line is the saturation curve of R290.

The condenser rows mark saturated vapour and saturated liquid. The last
row marks saturated vapour in the evaporator. Across the expansion valve,
pressure falls from **2.097 to 0.467 MPa** while enthalpy stays at
**353.50 kJ/kg**. This is isenthalpic expansion.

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

Make the tank heat exchanger smaller: raise its rating-point LMTD
(``LMTD_tank_hx_rated``, the mean temperature difference that carries the
nameplate duty) from 4 to 5 K. Its conductance, the nameplate over the LMTD,
falls from 3,750 to 3,000 W/K. Append this to ``first.py`` to repeat the 8 kW
request with just this change.

.. code-block:: python

   smaller = AirSourceHeatPumpBoiler(LMTD_tank_hx_rated=5)
   trial = smaller.analyze_steady(
       T0=5, T_tank_w=55, Q_ref_tank=8_000
   )
   temp = trial["T_ref_cmp_out [°C]"]
   trial_cop = trial["cop_sys [-]"]
   print(f"Discharge {temp:.2f} °C")
   print(f"System COP {trial_cop:.2f}")

At lower conductance the exchanger needs a larger temperature difference
to deliver the same heat. Discharge temperature rises to **81.86 °C**
and system COP falls to **2.39**.

Swapping the refrigerant
========================

Change the refrigerant in the constructor. TMHP recalculates the rated
compressor speed for the new fluid. Any CoolProp pure or pseudo-pure refrigerant whose cycle stays
subcritical works at a suitable :doc:`rating condition </concepts/shared/compressor>`. R744 and
user-defined ``HEOS::`` mixtures are not supported
(:doc:`/concepts/refrigerant-and-coolprop`).

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   AirSourceHeatPumpBoiler(ref="R32")
   AirSourceHeatPumpBoiler(ref="R410A")
   AirSourceHeatPumpBoiler(ref="R134a")

.. _first-cycle-warning:
.. _why-you-see-a-warning:

Why R32 and R410A warn
----------------------

Creating the R32 or the R410A boiler shows an ``OperatingLimitWarning``.
At rated duty the default tank heat exchanger needs a 7 K temperature
difference, so the compressor's 65 °C condensing limit leaves about
58 °C for the tank. Above that the compressor reduces its duty, down to its
lowest speed at about 63 °C. TMHP therefore shifts the default thermostat
range from 60–65 °C to about **60–63 °C**. The 8 kW request above, against a
55 °C tank, still runs in full with either refrigerant. R290 and R134a keep
the 60–65 °C range.

Next steps
==========

.. container:: next-steps

   :doc:`Run a day <first-dynamic-simulation>` and follow the tank temperature through hot-water use.

   Reuse the ASHPB in the :doc:`EnergyPlus plant plugin </integrations/energyplus-python>`
   for steady calls with an EnergyPlus tank. For FMI co-simulation,
   :doc:`export an FMU </integrations/fmu>` that advances its own tank temperature.

   :doc:`Choose a model </models/index>` for a different source or demand and check its :doc:`required inputs <minimal-input>`.

   :doc:`Browse the API </api/index>` for class signatures, subsystems and helpers.
