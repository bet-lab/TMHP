.. _operating-range:

==========================================
Check a machine at the standard conditions
==========================================

Before a simulation is set up, ``operating_range()`` asks a machine the
standard test conditions of its kind and returns one row per condition:
whether the compressor runs (``runs``), whether it delivers the nameplate
duty (``meets_request``) or a reduced one (``capacity_clamped == "max"`` with
its ``capacity_binding``), the ``failure_reason`` of a point it does not run
(``compressor_min_speed`` with ``Q_min [W]`` for a request the speed floor
delivers more than), its ``cop_sys [-]``, and the limit in the words of the
:ref:`warnings <operating-limit-warning>` (``limit``). Every family has the
method and the table has the same columns for all of them
(``tmhp.standard_conditions.COLUMNS``).

.. code-block:: python

   import tmhp

   hp = tmhp.AirSourceHeatPumpBoiler(ref="R32")
   table = hp.operating_range()
   print(table[["condition", "T_tank_w [°C]", "runs", "meets_request", "capacity_binding", "failure_reason"]])
   for line in table["limit"].dropna():
       print(line)

The default conditions follow the names and temperatures of EN 14511-2 (rating
conditions) and EN 14825 (part-load conditions); the ground-loop cooling point
follows ISO 13256-1. The source side comes first: ``A`` outdoor air (dry bulb),
``B`` brine and ``W`` water entering the heat pump; then the water leaving it
(boilers) or the indoor air (space heat pumps). Each is requested at the
nameplate duty ``hp_capacity``.

.. list-table::
    :class: stack-narrow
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

**Which model input a standard temperature is.** The outdoor air is ``T0``
and its standard wet bulb, where one is given, the outdoor humidity
``RH_out`` (the frost correction). The brine or source water entering the heat
pump is ``T_source`` of GSHPB and WSHPB; GSHP has no such argument (its source
is the fluid leaving the borefield, the state ``T_bhe_f_out``), so its
conditions are solved with ``T_bhe_f_out`` at the brine temperature. A GSHP
with ground-flow control solves its source from the borehole wall instead, so
no brine temperature can be imposed and ``operating_range()`` refuses it
(``ValueError``) rather than report a condition it did not solve. The indoor
air is ``T_a_room``. The ASHP cooling condition is solved at
:ref:`the model's default room humidity <ashp-default-room-humidity>`, 47 %,
which is the 19 °C indoor wet bulb of the standard (column ``RH_room [-]``);
the GSHP takes no room humidity.

For a boiler, **W55** specifies a target of 55 °C for the water
*leaving* the heat pump (``T_load_side [°C]``). The ``T_tank_w [°C]``
column gives the water *entering* the condenser. With the default
plate condensers, ``operating_range()`` sets the inlet as follows.

* ASHPB adjusts the flow for the requested duty and the EN 14511 rise
  (:func:`tmhp.standard_conditions.en14511_water_rise`). W55 uses an
  8 K rise and a 47 °C inlet.
* GSHPB and WSHPB keep ``m_dot_w_rated``. Subtract the requested duty
  divided by ``m_dot_w_rated × c_w`` from the target. At full duty
  the default rise is 5 K, so W55 uses a 50 °C inlet.

The :doc:`constructor reference point </concepts/shared/compressor>` uses
rated flow for all three families. With no circulation
(``m_dot_w_rated=0``) the tank is at the named temperature.
Set ``sink_offset_K`` to specify how far below the target to set the tank
at rated flow. A value of zero holds the tank at the named temperature.

.. code-block:: python

   import tmhp

   hp = tmhp.AirSourceHeatPumpBoiler(ref="R32")
   leaving = hp.operating_range()                 # EN 14511: water enters the rise below the leaving water
   tank = hp.operating_range(sink_offset_K=0.0)   # tank water at the named temperature
   print(leaving[["condition", "T_tank_w [°C]", "runs", "failure_reason"]])
   print(tank[["condition", "T_tank_w [°C]", "runs", "failure_reason"]])

**Part load and other conditions.** A condition is a
``tmhp.StandardCondition``; ``at_part_load`` asks it at a share of the
nameplate duty, and a list of one's own replaces the defaults. The ``inputs``
column holds the keyword arguments each row was solved with, so a row can be
reproduced with ``hp.analyze_steady(**row["inputs"])``.

.. code-block:: python

   import tmhp
   from tmhp.standard_conditions import AIR_TO_WATER

   hp = tmhp.AirSourceHeatPumpBoiler()
   mine = tmhp.StandardCondition("A-2/W45", "heating", -2.0, 45.0, outdoor_wet_bulb_C=-3.0)
   table = hp.operating_range([AIR_TO_WATER[0].at_part_load(0.3), mine])
   row = table.iloc[0]
   print(row["Q_request [W]"], row["failure_reason"], row["Q_min [W]"], row["cop_sys [-]"])

**Quiet, and the model is unchanged.** The solves issue no
``OperatingLimitWarning`` (the ``limit`` column is the text a warning would
carry) and they do not use up the once-per-model notice of a later
``analyze_steady`` call. Each condition is solved on a shallow copy of the
model, so what a solve writes on the model stays on the copy.

**Why it is a method and not part of construction.** It solves the cycle at
every condition, which costs far more than building an air-source model.
The times below are medians of three runs, each in a fresh process, on an
Apple-silicon Mac that other jobs shared; read them as orders of magnitude.

.. list-table::
    :class: stack-narrow
    :header-rows: 1
    :widths: 30 14 20 20 16

    * - Model (default constructor)
      - Conditions
      - Construction
      - ``operating_range()``
      - Ratio
    * - ASHPB (R290)
      - 8
      - 5.6 ms
      - 0.036 s
      - 6 ×
    * - ASHPB, ``ref="R32"``
      - 8
      - 5.9 ms
      - 0.41 s
      - 69 ×
    * - ASHP
      - 5
      - 3.9 ms
      - 0.12 s
      - 30 ×
    * - GSHPB
      - 3
      - 207 ms
      - 0.007 s
      - 0.03 ×
    * - WSHPB
      - 2
      - 6.5 ms
      - 0.006 s
      - 0.9 ×
    * - GSHP
      - 2
      - 219 ms
      - 0.015 s
      - 0.07 ×

The air-source models would be built 6 to 70 times more slowly, and a sweep
that builds a model per point would pay that every time, for a check most
callers make once.
