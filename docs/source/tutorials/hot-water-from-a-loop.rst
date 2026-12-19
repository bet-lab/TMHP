======================================
Heat water from a ground or water loop
======================================

Run the GSHPB and the WSHPB on the same hot water draws. For a tank
heated by outdoor air (the ASHPB, air-to-water), see
:doc:`Simulate a day of hot water use <realistic-dynamic-simulation>` or
:ref:`Preheat mains water with a solar collector <solar-preheat-example>`.

The example requests 30 L over ten minutes. Both tanks
start at 50 °C. For the WSHPB, supply the water temperature
around the submerged coil at each step. For the GSHPB,
the model calculates the borehole temperature.

.. code-block:: python

   import numpy as np
   from tmhp import GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
   from tmhp.dhw import summarize_dhw_service

   dt_s = 300
   draw = np.zeros(12)
   draw[:2] = 3e-3 / 60  # 3 L/min in m³/s
   inputs = dict(
       simulation_period_sec=len(draw) * dt_s,
       dt_s=dt_s,
       T_tank_w_init_C=50.0,
       dhw_usage_schedule=draw,
       T0_schedule=np.full(len(draw), 7.0),
   )
   borehole = GroundSourceHeatPumpBoiler().analyze_dynamic(**inputs)
   water = WaterSourceHeatPumpBoiler().analyze_dynamic(
       **inputs, T_source_w_schedule=np.full(len(draw), 15.0)
   )
   for name, run in [("Ground", borehole), ("Water", water)]:
       service = summarize_dhw_service(run, dt_s)
       print(name, "electricity (kWh)", run["E_tot [W]"].sum() * dt_s / 3.6e6)
       print("Unmet hot water (kWh)", service["Q_dhw_unmet [kWh]"])

Compare delivered hot water and final ``T_tank_w [°C]`` as well as
electricity. A tank that finishes colder has less energy stored.
See :ref:`GSHPB sizing <gshpb-defaults>` and :ref:`WSHPB sizing <wshpb-defaults>` for loop settings.
