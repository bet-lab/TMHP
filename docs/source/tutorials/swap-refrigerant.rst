.. index:: ! refrigerant, ! GWP

====================
Compare refrigerants
====================

One argument, ``ref``, changes the refrigerant of a model. The defaults that
depend on the fluid follow it: the displacement of the compressor, its rated
speed and the limits of the operating range. This page shows which refrigerants
TMHP runs, how hot each can make the water, and what one operating point looks
like with four of them.

.. _reference-table:
.. _refrigerant-properties:
.. _refrigerant-catalogue:
.. _picking-by-application:
.. _screening-criteria-summary:

Which refrigerants run
======================

.. chart:: range-chart
   :data: refrigerant-limits
   :name: refrigerant-limits-chart
   :alt: Condensing limits of nine refrigerants. R407C, R32 and R410A stop at 65 °C, R717 at 70, R1234yf and R290 at 75, R134a at 80, R1234ze(E) at 90 and R600a at 100 °C.

   The bar ends at the condensing limit ``T_cond_max``, the highest condensing
   temperature at which TMHP lets the compressor run by default. On the right is
   the highest set point the tank of the default 15 kW ASHPB can have. For most
   refrigerants it lies 1.2 to 2.1 K below the limit, the temperature difference
   its heat exchanger needs at the smallest duty. R407C condenses over a range of
   temperatures and loses another 4 K. With R717 the discharge temperature and
   with R600a the pressure ratio rule out charging at a reduced duty, and 7 K
   remain, the difference at full duty.

The limit of the compressor, not the critical temperature, decides how hot the
water gets. Ammonia (R717) shows it: its critical temperature is 132 °C, yet its
default limit is 70 °C, because that is the pressure class its common heat-pump
compressors are built for. If yours has another limit, pass it as ``T_cond_max``.
A request that needs a higher condensing temperature returns
``failure_reason == "condensing_temp_above_max"``
(:ref:`condensing limit <condensing-limit>`).

Ammonia also has the hottest discharge gas. With the suction dry, as by default,
its machine is stopped by the discharge limit ``T_dis_max`` (135 °C) before that:
it heats a tank to 49 °C in outdoor air of 20 °C and to 41 °C at 7 °C, not to the
63 °C of the chart. Cooling the suction with ``x_suction_min=0.9`` takes it there at
20 °C (:doc:`/concepts/shared/discharge-limit`).

What else separates them:

.. list-table:: Size of the compressor, climate effect and safety
    :name: refrigerant-size-and-safety
    :header-rows: 1
    :widths: 24 34 20 22

    * - Refrigerant
      - Displacement [cm³/rev per kW]
      - GWP\ :sub:`100`
      - Safety class
    * - R32
      - 3.01
      - 675
      - A2L
    * - R407C
      - 5.21
      - 1774
      - A1
    * - R410A
      - 3.33
      - 2088
      - A1
    * - R717
      - 4.15
      - 0
      - B2L
    * - R1234yf
      - 7.80
      - 0.5
      - A2L
    * - R290
      - 5.62
      - 0.02
      - A3
    * - R134a
      - 7.31
      - 1430
      - A1
    * - R1234ze(E)
      - 9.75
      - 1.4
      - A2L
    * - R600a
      - 13.54
      - 0
      - A3

The displacement is the default of every family for each kilowatt of
``hp_capacity``: R600a needs a compressor 2.4 times as large as R290 for the
same duty. In the safety class of ASHRAE Standard 34, A is lower and B higher
toxicity; 1 does not spread a flame, 2L burns slowly and 3 is highly flammable.
The GWP values are those of `Regulation (EU) 2024/573
<https://eur-lex.europa.eu/eli/reg/2024/573/oj/eng>`_, Annexes I, II and VI; a blend
has the mass-weighted mean of its components.

.. dropdown:: Where each condensing limit comes from

   The defaults are the upper end of the high-side working range that
   compressor makers publish for each fluid.

   .. list-table::
       :header-rows: 1
       :widths: 42 58

       * - Refrigerant
         - Basis of the limit
       * - R32, difluoromethane
         - Danfoss DSF scrolls, high side to 43 bar(g)
       * - R407C, blend of R32, R125 and R134a
         - Danfoss HHP heat-pump scrolls, 27.4 bar(g), as a dew point
       * - R410A, blend of R32 and R125
         - Copeland ZP K5E and Danfoss PSH and DSH scrolls
       * - R717, ammonia
         - The 40 bar class of ammonia heat-pump compressors. Machines
           for 50 and 63 bar reach 82–95 °C
       * - R1234yf, 2,3,3,3-tetrafluoropropene
         - No published envelope found. About 20 K below the critical
           temperature, as for R290
       * - R290, propane
         - Copeland ZH heat-pump scrolls, 28 bar(g)
       * - R134a, 1,1,1,2-tetrafluoroethane
         - Danfoss VZN with R513A, which has the pressures of R134a
       * - R1234ze(E), trans-1,3,3,3-tetrafluoropropene
         - Danfoss PSG, 25.3 bar(g)
       * - R600a, isobutane
         - Danfoss PSG, 19.6 bar(g)

   For any other fluid the limit is the dew point at 0.9 of its critical
   pressure. :mod:`tmhp.compressor_envelope` gives the sources in full.

Not available
-------------

- **R744** (carbon dioxide) needs a transcritical cycle, and TMHP solves a
  subcritical one. The boiler constructors refuse R744 with a ``ValueError``
  because its critical temperature (31.0 °C) is not above the delivery set point
  (40 °C by default). The space-conditioning constructors raise
  ``ReferenceStateError``.
- **R454B** and **R513A** raise a ``ValueError``: CoolProp has no fluid of these
  names, and TMHP does not run a mixture you define yourself.

:doc:`/concepts/refrigerant-and-coolprop` gives the reasons.

.. _sweep:

Sweep four refrigerants
=======================

The ASHPB (air-to-water) delivers 8 kW to a tank at 55 °C with outdoor air at
5 °C. Every model is built with its defaults, so each has the compressor its
refrigerant needs. Frost and defrost are included.

.. code-block:: python

   import pandas as pd

   from tmhp import AirSourceHeatPumpBoiler

   refrigerants = ["R32", "R290", "R410A", "R134a"]
   keys = [
       "T_ref_evap_sat [°C]", "T_ref_cond_sat_v [°C]",
       "P_ref_evap_sat [Pa]", "P_ref_cond_sat_v [Pa]",
       "E_cmp [W]", "cop_ref [-]", "cop_sys [-]", "failure_reason",
   ]

   rows = {}
   for ref in refrigerants:
       ashpb = AirSourceHeatPumpBoiler(ref=ref)
       result = ashpb.analyze_steady(T_tank_w=55.0, T0=5.0, Q_ref_tank=8_000)
       rows[ref] = {key: result[key] for key in keys}

   df = pd.DataFrame(rows)
   print(df)

The constructor warns for R32 and R410A that it lowers the thermostat of the
tank from 65 to 63 °C. The steady calculation sets the tank temperature itself and is not
affected.

.. list-table:: 8 kW to a 55 °C tank at 5 °C outdoors
    :name: refrigerant-sweep-result
    :header-rows: 1
    :widths: 34 16 17 16 17

    * - Result
      - R32
      - R290
      - R410A
      - R134a
    * - Evaporating temperature [°C]
      - −0.5
      - −0.5
      - −0.5
      - −0.5
    * - Condensing temperature [°C]
      - 59.6
      - 59.6
      - 59.6
      - 59.6
    * - Evaporating pressure [MPa]
      - 0.80
      - 0.47
      - 0.79
      - 0.29
    * - Condensing pressure [MPa]
      - 3.89
      - 2.10
      - 3.81
      - 1.66
    * - Compressor power [kW]
      - 3.30
      - 3.36
      - 3.56
      - 3.45
    * - System COP [-]
      - 2.41
      - 2.36
      - 2.23
      - 2.30

.. _the-cycles-side-by-side:
.. _compare-two-cycle-diagrams:

Reading the result
==================

- **The temperatures stay.** Evaporating and condensing temperature agree
  within 0.2 K, because the heat exchangers and the duty set them, not the fluid.
- **The pressures change.** R290 condenses at just over half the pressure of
  R32, and R134a at the lowest of the four. The compressor and the pipes of a
  real machine are built for one of these, so a sweep compares four machines,
  not one machine with four fluids in it.
- **The COP changes a little.** The best and the worst are 8 % apart here.
  Another outdoor or water temperature can change the order, so compare the
  candidates over your own schedule as well
  (:doc:`realistic-dynamic-simulation`). ``cop_sys`` includes the fan and the
  defrost; ``cop_ref`` is that of the refrigerant cycle alone.

If a row has a ``failure_reason`` other than ``none``,
:doc:`/results/failure-reasons` says what to change.

.. dropdown:: The four cycles on P–h diagrams

   .. figure:: ../_static/refrigerant_compare_ph.svg
       :alt: Four pressure–enthalpy cycles. System COP is 2.41 for R32,
           2.36 for R290, 2.23 for R410A and 2.30 for R134a.
       :name: refrigerant-cycles
       :align: center
       :width: 100%

       The four cycles of the sweep on one pressure scale. The upper horizontal
       line of each is the condensing pressure, the lower one the evaporating
       pressure. The dashed paths join the running refrigerant states.

To move the source, the sink and the state points of two refrigerants
yourself, use the :ref:`Cycle explorer <cycle-explorer>`.
