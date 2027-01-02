.. _operating-range:

==========================================
Check a machine at the standard conditions
==========================================

``operating_range()`` runs a machine at the standard test conditions of its
kind before a simulation is set up. The five default machines run at all of
theirs and deliver the nameplate duty ``hp_capacity`` at each: the default ASHPB
with a system COP of 4.92 at A7/W35 and 1.69 at A−15/W55.

.. chart:: operating-map
   :data: operating-map-ratings
   :name: operating-map-ratings-chart
   :alt: Requested duty against the source temperature for each default machine, with its standard rating points. Every point lies between the smallest and the largest duty of its machine, so each one runs and delivers the nameplate duty.

   The points are asked at the nameplate duty. :doc:`/results/operating-limits`
   describes the limits at the edge. An air-source point is solved at the wet
   bulb its standard gives, the map around it at the default outdoor humidity.

Check your own machine
======================

The method returns one row for each condition. The 15 kW R32 boiler falls short
of its 15 kW in two of the eight. At A−10/W55 and A−15/W55 the discharge temperature
reaches its limit of 150 °C, and the boiler runs at a smaller duty:

.. code-block:: python

   import tmhp

   hp = tmhp.AirSourceHeatPumpBoiler(ref="R32")
   table = hp.operating_range()
   short = table[~table["meets_request"]]
   keys = ["condition", "Q_delivered [W]", "failure_reason"]
   print(short[keys].round(-1))

.. code-block:: text

     condition  Q_delivered [W] failure_reason
   6  A-10/W55          13310.0           none
   7  A-15/W55           6840.0           none

* ``runs`` says whether the compressor runs, ``meets_request`` whether it
  delivers the duty asked for.
* A reduced duty has ``capacity_clamped == "max"`` and names its limit in
  ``capacity_binding``. A point that does not run has a ``failure_reason``
  (:doc:`/results/failure-reasons`).
* ``limit`` says it in full, in the words of the
  :ref:`warnings <operating-limit-warning>`: what is delivered, the limit with
  its value and what to change. The table itself warns of nothing.
* ``inputs`` holds the arguments of the row: ``hp.analyze_steady(**row["inputs"])``
  gives its full result.

Every family has the same columns (``tmhp.standard_conditions.COLUMNS``).

.. dropdown:: The model is left unchanged

   Each condition is solved on a shallow copy of the model, so what a solve
   writes on the model stays on the copy. The solves do not use up the
   once-per-model warning of a later ``analyze_steady`` call either.

.. dropdown:: What the check costs

   It solves the cycle at every condition, so construction does not run it. For
   ASHP and ASHPB it takes from tens of times to more than a hundred times as
   long as building the model, still well under a second. A sweep that builds a
   model for each point would pay that every time. For GSHP and GSHPB, whose
   construction prepares the ground response, it takes about a tenth of the
   construction time or less; for WSHPB the two take about as long.

What a condition sets
=====================

The name gives the source first: ``A`` outdoor air (dry bulb), ``B`` brine or
``W`` water entering the heat pump. Then comes the water leaving it (boilers) or
the indoor air (space heat pumps).

.. dropdown:: The conditions of each family and their standards

    The names and temperatures are those of EN 14511-2 (rating conditions) and
    EN 14825 (part-load conditions). The ground-loop cooling point follows
    ISO 13256-1.

    .. list-table::
        :class: stack-narrow stack-term
        :header-rows: 1
        :widths: 14 30 56

        * - Family
          - Conditions
          - Basis
        * - ASHPB
          - A7/W35, A2/W35, A-7/W35, A7/W55, A2/W55, A-7/W55, A-10/W55, A-15/W55
          - EN 14511-2 standard rating (A7/W35, A7/W55) and application rating
            conditions; A-7 is EN 14825 condition A, A-10 the operation limit of
            the average climate (``tmhp.standard_conditions.AIR_TO_WATER``)
        * - ASHP
          - A7/20, A2/20, A-7/20, A-15/20 (heating); A35/27 (cooling)
          - EN 14511-2 standard rating (A7/20, A35/27) and application rating
            conditions (``AIR_TO_AIR``)
        * - GSHPB
          - B0/W35, B0/W55, B-5/W45
          - EN 14511-2 brine-to-water conditions (``BRINE_TO_WATER``)
        * - WSHPB
          - W10/W35, W10/W55
          - EN 14511-2 water-to-water conditions (``WATER_TO_WATER``)
        * - GSHP
          - B0/20 (heating), B25/27 (cooling)
          - EN 14511-2 brine-to-air heating; ISO 13256-1 ground-loop cooling
            (``BRINE_TO_AIR``)

.. dropdown:: Which model input each temperature sets

    .. list-table::
        :class: stack-narrow stack-term
        :header-rows: 1
        :widths: 40 60

        * - Standard temperature
          - Model input
        * - Outdoor air, dry bulb
          - ``T0``
        * - Outdoor air, wet bulb where one is given
          - ``RH_out``, which the frost correction uses
        * - Brine or water entering GSHPB or WSHPB
          - ``T_source``
        * - Brine entering GSHP
          - ``T_bhe_f_out``, the state of the fluid leaving the borefield; GSHP has
            no argument for it
        * - Indoor air, dry bulb
          - ``T_a_room``
        * - Indoor air, wet bulb (ASHP cooling)
          - ``RH_room``, left at :ref:`its default <ashp-default-room-humidity>`,
            47 %, which is the 19 °C wet bulb of the standard (column
            ``RH_room [-]``); GSHP takes no room humidity
        * - Water leaving a boiler
          - ``T_tank_w``, from the water temperature rise of the next section

A GSHP with ground-flow control solves its source from the borehole wall, so no
brine temperature can be imposed: ``operating_range()`` raises ``ValueError``.

.. _rating-water-temperature:

Water entering and leaving a boiler
===================================

**W55** is the temperature of the water *leaving* the heat pump
(``T_load_side [°C]``). ``T_tank_w [°C]`` is the water *entering* the
condenser. With the default plate condensers ``operating_range()`` sets it as
follows.

* ASHPB adjusts the flow for the requested duty and the EN 14511 rise
  (:func:`tmhp.standard_conditions.en14511_water_rise`). W55 uses an
  8 K rise and a 47 °C inlet.
* GSHPB and WSHPB keep ``m_dot_w_rated``. Subtract the requested duty
  divided by ``m_dot_w_rated × c_w`` from the target. At full duty
  the default rise is 5 K, so W55 uses a 50 °C inlet.

The :doc:`constructor reference point </concepts/shared/compressor>` uses
rated flow for all three families. With no circulation
(``m_dot_w_rated=0``) the tank is at the named temperature.
``sink_offset_K`` specifies how far below the target the tank is set, at rated
flow: ``hp.operating_range(sink_offset_K=0.0)`` holds the tank at the named
temperature.

Part load and other conditions
==============================

A condition is a ``tmhp.StandardCondition``. ``at_part_load`` asks it at a share
of the nameplate duty, and a list of your own replaces the defaults:

.. code-block:: python

   import tmhp
   from tmhp.standard_conditions import AIR_TO_WATER

   hp = tmhp.AirSourceHeatPumpBoiler()
   part = AIR_TO_WATER[0].at_part_load(0.3)
   mine = tmhp.StandardCondition(
       "A-2/W45", "heating", -2.0, 45.0, outdoor_wet_bulb_C=-3.0
   )
   table = hp.operating_range([part, mine])
   print(table[["condition", "Q_request [W]", "cop_sys [-]"]].round(2))

.. code-block:: text

     condition  Q_request [W]  cop_sys [-]
   0    A7/W35         4500.0         3.79
   1   A-2/W45        15000.0         2.56
