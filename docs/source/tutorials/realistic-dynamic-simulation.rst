===============================
Simulate a day of hot water use
===============================

Run an ASHPB (air-to-water) for one day. The tank
starts at 55 °C and supplies 100 L of domestic hot water (DHW) in
two draws. The compressor starts 3 times: at midnight, in the cold morning and
in the evening. Why does it reduce its output and wait, even though every draw
is met?

Follow the tank through the day
===============================

.. raw:: html
   :file: ../_static/html/day-explorer.html

.. figure:: ../_static/dynamic_24h_timeseries.svg
    :figclass: day-static
    :alt: Two draw peaks at 07:00 and 19:00, a tank between 56 and 63 °C
        that is charged at midnight, held below 58 °C in the cold morning
        and charged again in the evening, and cumulative system COP ending
        at 2.18.
    :align: center
    :width: 100%

    The R32 ASHPB uses its default controls, including frost and defrost.
    Dashed lines mark the effective thermostat bounds. Cumulative system
    COP divides heat delivered to the tank by total electricity since
    midnight.

At **00:00** the tank is below the lower bound and the boiler starts in
outdoor air of 2.9 °C. R32 reaches its 65 °C condensing limit within the first
minute, and the boiler lowers its duty as the tank warms: 13.8 kW in the
second minute, 5.1 kW at 00:07. It stops at 62.3 °C, where the discharge
reaches its 150 °C limit.

In colder air the discharge limit rules out charging at a reduced duty, and
the boiler heats the tank to 58.0 °C at most. The tank is warmer than that and
cools without heat, also below the lower bound. When it falls below 58.0 °C at
**06:49**, the outdoor air is at −2.1 °C and no duty keeps the discharge below
its limit. The morning draw peaks at **07:00**, and the tank supplies it.

At **07:01** the tank is at 57.1 °C, the hottest at which the discharge limit
leaves a duty. The boiler starts and holds the tank there. That temperature
rises as the air warms, and from 07:39 the boiler holds the tank at 58.0 °C. At
**09:01** the air is at 1.0 °C, charging
above 58.0 °C at a reduced duty resumes, and the tank follows the rising end of
the charge to the upper bound at 10:19. The evening start is at **18:01**. In
the warmer outdoor air the boiler heats the tank with less electricity and holds
it near the upper bound until 22:03.

The dashed band ends below the default 65 °C. R32 condenses at 65 °C at most,
and the smallest duty the compressor runs at needs 1.8 K of that across the
tank heat exchanger, so the constructor lowers the band to 60–63 °C with a
warning. :ref:`time-step-and-thermostat` gives the rule, and
:doc:`/concepts/shared/condensing-limit-charging` the reduced duty.

The code below reproduces the 100 L day. The **High demand** comparison
uses peaks of 12 and 8 L/min at 07:00 and 20:00. It starts at 50 °C
and the air ranges from 1 to 13 °C.

The schedule arrays
===================

.. code-block:: python

   import numpy as np

   simulation_period_sec = 24 * 3600
   dt_s                  = 60
   n_steps               = simulation_period_sec // dt_s
   minute_of_day         = np.arange(n_steps)
   hour_of_day           = minute_of_day / 60.0

   # Outdoor temperature: cosine, low at ~05:00, high at ~17:00 (12 h shift)
   T0_mean      = 5.0     # °C — daily mean
   T0_amplitude = 8.0     # ±°C
   T0_schedule  = T0_mean - T0_amplitude * np.cos(
       2 * np.pi * (hour_of_day - 5.0) / 24.0,
   )

   # DHW draw: two gaussian peaks (~07:00 and ~19:00).
   # 100 L over the day, spread across the two peaks.
   def gaussian_peak(center_h, sigma_h, total_volume_m3):
       weight = np.exp(-0.5 * ((hour_of_day - center_h) / sigma_h) ** 2)
       weight /= weight.sum()
       return weight * (total_volume_m3 / dt_s)   # m³/s per step

   dhw_morning = gaussian_peak(center_h=7.0,  sigma_h=0.6, total_volume_m3=0.040)
   dhw_evening = gaussian_peak(center_h=19.0, sigma_h=0.8, total_volume_m3=0.060)
   dhw_usage_schedule = dhw_morning + dhw_evening

Running and saving
==================

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   ashpb = AirSourceHeatPumpBoiler(ref="R32")

   df = ashpb.analyze_dynamic(
       simulation_period_sec = simulation_period_sec,
       dt_s                  = dt_s,
       T_tank_w_init_C       = 55.0,
       dhw_usage_schedule    = dhw_usage_schedule,
       T0_schedule           = T0_schedule,
       result_save_csv_path  = "run_realistic.csv",
   )

``result_save_csv_path`` writes the per-step DataFrame to disk in
the same shape as the returned object — convenient for piping
into pandas / Excel without re-running the simulation.

The run takes a minute or two. The temperature at which a charge ends depends on
the outdoor air, which changes every minute here, and the model solves for it
in each minute that reaches the condensing limit.

Inspecting the run
==================

.. code-block:: python

   # Energy balance over the day
   E_cmp_kWh   = df["E_cmp [W]"].sum() * dt_s / 3.6e6
   E_tot_kWh   = df["E_tot [W]"].sum() * dt_s / 3.6e6
   Q_cond_kWh  = df["Q_ref_tank [W]"].sum() * dt_s / 3.6e6
   cop_sys_day = Q_cond_kWh / E_tot_kWh

   print(f"Total compressor energy  : {E_cmp_kWh:5.2f} kWh")
   print(f"Total electricity        : {E_tot_kWh:5.2f} kWh")
   print(f"Heat delivered to tank   : {Q_cond_kWh:5.2f} kWh")
   print(f"Daily COP_sys            : {cop_sys_day:5.2f}")
   print(f"Compressor run time      : {df['runtime_fraction [-]'].sum() * dt_s / 3600:5.2f} h, "
         f"{int(df['hp_starts [-]'].sum())} starts")

   # When did the heat pump struggle?
   from collections import Counter
   print(Counter(df["failure_reason"]))
   limits = df.attrs["operating_limits"]
   print(limits["limited_steps [-]"], limits["limited_bindings"])
   print(limits["Q_dhw_unmet [kWh]"])

The 100 L day delivers **5.39 kWh** to the tank and uses **2.48 kWh**
of electricity for a **system COP of 2.18**. Each heat and power value
already includes the fraction of the minute the compressor ran. Multiply
the sum by the step duration once. A row's ``cop_sys [-]`` is defined
only while the compressor runs. The cumulative ratio stays constant
while the unit is off.

The summary counts 450 one-minute steps that deliver less than the duty asked
for. In 347 of them the condensing limit holds the compressor
(``capacity_binding="condensing_temperature"``), which runs for only a part of
the minute in most of them. In the other 103, in the cold morning, the discharge
temperature reaches ``T_dis_max`` (``"discharge_temperature"``). In 10 more steps
the thermostat calls for heat and no duty stays below that limit: the unit is off with
``failure_reason="discharge_temp_above_max"``, and the next step tries again.
The other 1,430 rows report ``"none"``. The tank still meets the entire
hot-water request, so unmet DHW heat is 0 kWh.

With the default refrigerant, R290 (leave out ``ref="R32"``), the same code
runs the day in five starts without reaching a limit, and the thermostat keeps
its 60–65 °C. Compare :ref:`hot-water-service` and
:doc:`/results/failure-reasons` for these two diagnostics.

Where to go next
================

- Replace the synthetic outdoor schedule with real weather data
  resampled to your ``dt_s``.
- Drive a multi-day or annual run by concatenating schedules and
  passing the longer ``simulation_period_sec``.
- Plug in subsystems (STC, PV/ESS) — see
  :doc:`/api/models/ashpb`.
