Space conditioning and water heating
=====================================

Use a signed load schedule for a room and a water draw schedule for a
tank. For a tank heated by outdoor air, start with the
:doc:`24-hour hot-water run <realistic-dynamic-simulation>` or
:ref:`compare it with solar preheating <solar-preheat-example>`.

Heating and cooling over a day
==============================

A negative ``Q_r_iu_schedule`` requests heating, a positive value requests
cooling and zero turns the unit off. These loads are indoor coil duties
in watts. For an air-source unit driven by a building's net sensible
loads, use ``request_basis="sensible"`` and supply room humidity for
wet-coil cooling.

.. code-block:: python

   import numpy as np
   import pandas as pd
   from tmhp import AirSourceHeatPump, GroundSourceHeatPump

   def run_hours(model, hours):
       dt_s = 3600
       rows = model.analyze_dynamic(
           simulation_period_sec=len(hours) * dt_s,
           dt_s=dt_s,
           Q_r_iu_schedule=hours["load_W"].to_numpy(),
           T0_schedule=hours["outdoor_C"].to_numpy(),
           T_a_room_schedule=hours["room_C"].to_numpy(),
       )
       watts = rows["E_tot [W]"]
       if not np.isfinite(watts).all():
           raise ValueError("Missing system power")
       kwh = watts * dt_s / 3.6e6
       request = rows["Q_request [W]"]
       print("Heating electricity (kWh)", kwh[request < 0].sum())
       print("Cooling electricity (kWh)", kwh[request > 0].sum())
       print("Unmet load (kWh)", rows["Q_unmet [W]"].sum() * dt_s / 3.6e6)
       return rows

   hour = np.arange(24)
   day = pd.DataFrame({
       "load_W": np.select([hour < 6, (hour >= 13) & (hour < 18)], [-2000, 2000], default=0),
       "outdoor_C": np.where(hour < 12, 7.0, 32.0),
       "room_C": np.where(hour < 12, 20.0, 26.0),
   })
   air = run_hours(AirSourceHeatPump(), day)

The unit heats for six hours and cools for five. ``E_tot [W]`` includes
the fans. Multiply each step's power by its duration in seconds and
divide by 3.6 million to get kWh. Check ``Q_unmet [W]`` before comparing
electricity use. If the unit falls short, inspect
:doc:`failure reasons and capacity limits </concepts/failure-reason-semantics>`.

.. _annual-electricity:

Annual heating and cooling electricity
======================================

Reuse ``run_hours`` above. Prepare ``hourly.csv`` with columns
``time,load_W,outdoor_C,room_C`` and one row per hour, beginning at
midnight on January 1. Use interval starts in UTC or a fixed local
standard time, written without a timezone suffix. For example, the
first row could be ``2026-01-01 00:00,-2000,7,20``.

.. code-block:: python

   hours = pd.read_csv("hourly.csv", parse_dates=["time"], index_col="time")
   year = hours.index[0].year
   expected = pd.date_range(f"{year}-01-01", f"{year + 1}-01-01", freq="h", inclusive="left")
   if not hours.index.equals(expected):
       raise ValueError("Expected one complete year of consecutive hourly timestamps")
   if not np.isfinite(hours[["load_W", "outdoor_C", "room_C"]].to_numpy()).all():
       raise ValueError("Check for missing loads or temperatures")
   annual = run_hours(AirSourceHeatPump(), hours)

The date check catches gaps, duplicates and out-of-order rows, including
the extra day in a leap year (8,784 hours, otherwise 8,760). If the input
has separate positive heating and cooling loads, compute
``load_W = cooling_W - heating_W`` for hours with just one active load.
Model simultaneous loads on separate units.

Ground-source space conditioning
=================================

Pass the same day to a ground-source unit. ``Ts`` sets the undisturbed
ground temperature. Outdoor air supplies the exergy reference. The
borehole exchanges heat with the ground according to the load history.

.. code-block:: python

   ground = run_hours(GroundSourceHeatPump(Ts=16.0), day)
   print(ground[["time [h]", "T_bhe_f_out [°C]", "E_pmp [W]", "E_tot [W]"]])

The total includes the loop pump. For a year, pass ``hours`` in a single
call so the borehole retains the effects of earlier loads. Each new
``analyze_dynamic()`` call starts a fresh ground history.

Hot water from the ground or a water loop
==========================================

This independent example requests 30 L over ten minutes. Both tanks
start at 50 °C. For the water-source boiler, supply the water temperature
around the submerged coil at each step. For the ground-source boiler,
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
