===============================
Heat and cool a room over a day
===============================

Run an ASHP (air-to-air) or a GSHP through a day of heating and
cooling with a signed load schedule, and read the electricity of each mode.

A negative ``Q_r_iu_schedule`` requests heating, a positive value requests
cooling and zero turns the unit off. These loads are indoor coil duties
in watts. For an ASHP driven by a building's net sensible
loads, use ``request_basis="sensible"``. In cooling its indoor coil also
condenses water from the room air: pass the room's relative humidity as
``RH_room_schedule`` where it is known, or the model uses
:ref:`its default, 47 % <ashp-default-room-humidity>`.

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
:doc:`failure reasons and capacity limits </results/failure-reasons>`.

Ground-source space conditioning
--------------------------------

Pass the same day to a GSHP. ``Ts`` sets the undisturbed
ground temperature. Outdoor air supplies the exergy reference. The
borehole exchanges heat with the ground according to the load history.
Its indoor coil is dry: a cooling load is all sensible heat, where part of
the ASHP's can be latent. At the 2 kW of this day it is not: the ASHP's coil
stays above the dew point of the room. To compare the two on the same sensible
duty at any load, run the ASHP with ``RH_room_schedule=np.zeros(len(hours))``.

.. code-block:: python

   ground = run_hours(GroundSourceHeatPump(Ts=16.0), day)
   print(ground[["time [h]", "T_bhe_f_out [°C]", "E_pmp [W]", "E_tot [W]"]])

.. chart:: run-chart
   :data: room-day
   :name: room-day-run
   :alt: Electricity and source temperature over the day. The ASHP takes 369 W while heating and 409 W while cooling. The GSHP takes 387 W in the first hour of heating and 400 W in the sixth, as its loop cools from 15.0 to 13.0 °C.

   The two runs of the code above: 2 kW of heating at 7 °C outdoors and 2 kW of
   cooling at 32 °C. The lower plot is what each unit takes heat from or gives it to.

Over the day the GSHP uses 4.11 kWh and the ASHP 4.26 kWh. The outdoor air stays
the same through each period, and so does the electricity of the ASHP. The
borehole answers to its own load: the loop liquid that enters the GSHP
(``T_bhe_f_out [°C]``) falls while the unit heats, recovers when it is off
and rises while it cools. In heating the GSHP takes more electricity than the
ASHP, and the difference grows as its loop cools. In cooling it takes less.

2 kW is half the nameplate of these units. Their compressors run below
30 rev/s, where the efficiency maps have no measured points
(:ref:`speeds outside the data <compressor-maps-low-speed>`).

``E_tot [W]`` of the GSHP includes the loop pump. For a year, pass ``hours`` in a single
call so the borehole retains the effects of earlier loads. Each new
``analyze_dynamic()`` call starts a fresh ground history.
