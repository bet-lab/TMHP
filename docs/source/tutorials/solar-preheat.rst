.. _solar-preheat-example:

===========================================
Preheat mains water with a solar collector
===========================================

Put a solar collector in the mains line that refills the tank of an
ASHPB (air-to-water). Then compare the compressor electricity with and
without the collector over the same day and the same draws. The collector
heats only the water that enters the tank, so it saves energy only while the
sun is up and water is drawn. :ref:`ashpb-stc-preheat` in the model theory
shows where the collector sits in the line and when it is bypassed.

Set up the collector
====================

Give the collector its area and orientation, and the local time of
simulation second 0 (``start_time``). The site defaults to Seoul; set
``latitude``, ``longitude`` and ``utc_offset_h`` for another one.

Start the run at local midnight: set ``start_time`` to that midnight and
begin your weather data and draws there. ``start_time`` places the sun, but
the collector's clock window (``preheat_start_hour`` to ``preheat_end_hour``,
6–18 h by default) counts hours from simulation second 0. A run that starts
at noon puts its noon draw at hour 0 of that clock, outside the window, and
the collector is bypassed even in full sun.

.. code-block:: python

   import numpy as np
   import pandas as pd
   import pvlib

   from tmhp import ASHPB_STC_preheat
   from tmhp.subsystems import SolarThermalCollector

   stc = SolarThermalCollector(
       A_stc=4.0,             # 4 m² collector area
       stc_tilt=35.0,
       stc_azimuth=180.0,
       start_time="2026-03-20",   # second 0 at local midnight (Seoul by default)
   )

   settings = dict(ref="R32", T_tank_w_lower_bound=50.0, T_tank_w_upper_bound=55.0)
   model = ASHPB_STC_preheat(stc=stc, **settings)

Supply the sun and the draws
============================

Use the same 50–55 °C thermostat band in both runs. At noon, draw
6 L/min of mixed water for 20 minutes (120 L in total). This gives
the collector make-up water to heat while the sun is up. Supply
direct-normal and diffuse-horizontal irradiance in W/m² for each step.
For measured global-horizontal data, split it first with
:func:`tmhp.weather.decompose_ghi_to_poa`; see
:ref:`the solar inputs <ashpb-solar-inputs>` for how the collector uses
the two schedules.

.. code-block:: python

   dt_s = 300
   n_steps = 24 * 3600 // dt_s

   # Clear-sky DNI / DHI for Seoul on the start day (step midpoints).
   site  = pvlib.location.Location(37.57, 126.98, "Asia/Seoul")
   times = pd.date_range("2026-03-20", periods=n_steps, freq=f"{dt_s}s", tz="Asia/Seoul")
   sky   = site.get_clearsky(times + pd.Timedelta(seconds=dt_s / 2))
   I_DN  = sky["dni"].to_numpy()
   I_dH  = sky["dhi"].to_numpy()

   T0 = np.full(n_steps, 5.0)
   dhw = np.zeros(n_steps)
   dhw[(times.hour == 12) & (times.minute < 20)] = 6e-3 / 60  # m³/s

   df = model.analyze_dynamic(
       simulation_period_sec = n_steps * dt_s,
       dt_s                  = dt_s,
       T_tank_w_init_C       = 50.0,
       dhw_usage_schedule    = dhw,
       T0_schedule           = T0,
       I_DN_schedule         = I_DN,
       I_dH_schedule         = I_dH,
   )

Compare with a boiler without the collector
===========================================

Run the same schedules through a base ``AirSourceHeatPumpBoiler``.
Multiply each step's mean compressor power by its duration and divide
the total by 3.6 million to convert joules to kWh.

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   base = AirSourceHeatPumpBoiler(**settings).analyze_dynamic(
       simulation_period_sec = n_steps * dt_s,
       dt_s                  = dt_s,
       T_tank_w_init_C       = 50.0,
       dhw_usage_schedule    = dhw,
       T0_schedule           = T0,
   )

   def daily_kwh(s, dt_s=dt_s):
       return float(s.sum()) * dt_s / 3.6e6

   saving = daily_kwh(base["E_cmp [W]"]) - daily_kwh(df["E_cmp [W]"])
   print(f"STC preheat saving: {saving:.2f} kWh/day")

.. chart:: run-chart
   :data: solar-preheat-day
   :name: solar-preheat-run
   :alt: Compressor electricity since midnight rises to 2.07 kWh without the collector and to 1.64 kWh with it, all of the difference at the noon draw. Without flow the collector reaches 148 °C.

   The day of the code above, with and without the collector. The compressor also
   runs for a few minutes at midnight, because the tank starts at the lower
   limit of the thermostat.

On this clear day, preheating saves about 0.43 kWh of compressor
electricity. Both tanks finish near 52.44 °C and meet the full draw.
During the draw the collector gives 3.0 kW and the water enters the
tank at 25–26 °C instead of 15 °C.
Moving the draw outside the preheat window removes that saving.

Check the collector between draws
=================================

The collector is bypassed whenever the clock is outside the
``preheat_start_hour``–``preheat_end_hour`` window or no water is drawn.
Between draws it has no flow, so on a clear
day it idles far above 100 °C (``T_stc_stag [°C]``, the lower plot above:
148 °C here) and the next draw passes through it. Check that column before relying on this placement
where draws are rare, or circulate tank water through the collector with
:class:`~tmhp.ASHPB_STC_tank` instead.

See :class:`~tmhp.ASHPB_STC_preheat` for the constructor parameters.
