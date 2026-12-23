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
