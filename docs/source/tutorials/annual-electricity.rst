.. _annual-electricity:

====================================
Calculate annual electricity and COP
====================================

Run a unit through a year of hourly loads, then sum its heating and
cooling electricity and work out its COP over the year. This page reuses
``run_hours`` and the imports from :doc:`heat-and-cool-a-room`.

Prepare ``hourly.csv`` with columns
``time,load_W,outdoor_C,room_C`` and one row per hour, beginning at
midnight on January 1. Use interval starts in UTC or a fixed local
standard time, written without a timezone suffix. For example, the
first row could be ``2026-01-01 00:00,-2000,7,20``.

.. dropdown:: No loads at hand? Write an example file
   :name: annual-example-file

   The outdoor air follows the season and the hour, and the load follows the
   outdoor air: heating below 11 °C, cooling above 26 °C.

   .. code-block:: python

      times = pd.date_range("2026-01-01", "2027-01-01", freq="h", inclusive="left", name="time")
      season = np.cos(2 * np.pi * (times.day_of_year - 20) / 365)
      afternoon = np.cos(2 * np.pi * (times.hour - 15) / 24)
      outdoor = np.asarray(12 - 14 * season + 4 * afternoon)
      heating_W = np.where(outdoor < 11, 180 * (18 - outdoor), 0)
      cooling_W = np.where(outdoor > 26, 1200 + 200 * (outdoor - 26), 0)
      example = pd.DataFrame({
          "load_W": cooling_W - heating_W,
          "outdoor_C": outdoor,
          "room_C": np.where(outdoor < 20, 20.0, 26.0),
      }, index=times)
      example.to_csv("hourly.csv")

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

COP over the year
=================

``cop_sys [-]`` times ``E_tot [W]`` is the heat the room air received or
gave up in a step, latent heat included where the coil condensed water. Sum it
over the hours of one mode and divide by the electricity of those hours.

.. code-block:: python

   room_heat = annual["cop_sys [-]"] * annual["E_tot [W]"]
   request = annual["Q_request [W]"]
   for mode, in_mode in [("Heating", request < 0), ("Cooling", request > 0)]:
       electricity = annual.loc[in_mode, "E_tot [W]"].sum()
       if electricity > 0:
           print(mode, "COP", room_heat[in_mode].sum() / electricity)
       else:
           print(mode, "COP undefined: no", mode.lower(), "electricity")

This is a ratio of sums. The mean of the hourly ``cop_sys [-]`` is a
different figure: it weights a light hour like a heavy one. A mode that
used no electricity in the year, such as cooling in a building that is
only heated, has no COP. Check ``Q_unmet [W]`` first; hours the unit fell
short count with what it delivered.

.. chart:: bar-chart
   :data: annual-months
   :name: annual-months
   :alt: Electricity of the default ASHP in each month of the example file. Heating takes 859 kWh in January, 121 kWh in April and none from May to September. Cooling takes 95 kWh in July.

   The default ASHP on the example file above. One day stands for each month:
   the 15th, times the days of the month.

These twelve days give a heating COP of 3.71. The mean of ``cop_sys [-]`` over
the heating hours is 4.27: the unit is most efficient in the mild hours, which
carry the smallest loads.
