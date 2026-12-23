.. _reduced-duty-charging:

================================
Charging at the condensing limit
================================

A boiler that keeps its nameplate duty has to stop charging at the *cut-out*, the tank temperature at
which its cycle condenses at the limit. An inverter unit lowers its duty there and goes on. With
``condensing_limit_control="reduce_duty"`` a dynamic run of an ASHPB, a GSHPB or a WSHPB does the
same: the charge ends at the set point, or where the limit leaves less than the smallest duty the
compressor can hold. In some cold or frosting source states another limit holds the compressor
first; the option is then withheld, and the charge ends at the cut-out as with the default,
``"stop"``.

.. chart:: xy-chart
   :data: charge-path
   :name: charge-path-chart
   :alt: Heat to the tank against tank temperature for one charge, with switches for the outdoor temperature and the control. At 15 °C outdoor the duty stays at 15 kW up to the cut-out at 58.0 °C, then falls along the condensing limit and ends at 62.8 °C, where it meets the smallest continuous duty of 4.7 kW. With the plain stop the charge ends at the cut-out.

   One charge of the 15 kW R32 ASHPB: set points of 60 and 63 °C, no draw, from 52 °C. The dot is its
   end. R32 because its cut-out lies inside the usual tank temperatures; that of the default R290 unit
   is 68.0 °C, and lower set points never meet the limit.

The limit as a duty
===================

The cycle condenses at the tank temperature plus ``Q / K_tank_hx``
(:ref:`the tank heat exchanger <ashpb-tank-hx>`). Held at the condensing limit ``T_reach``, the bubble
point of the limit pressure (:func:`tmhp.compressor_envelope.condensing_tank_reach`), it can therefore
deliver

.. math::

   Q_\mathrm{lim}(T) = K_\mathrm{tank,hx} \, (T_\mathrm{reach} - T)

to a tank at ``T``. The cut-out is where this line crosses ``hp_capacity``. The R32 unit of the
chart has a ``T_reach`` of 65.0 °C and gives up 2.14 kW for each kelvin the tank warms past 58.0 °C.

An outdoor coil that frosts takes a share of that heat: the line becomes
``m K_tank_hx (T_reach − T) − Q_defrost``, with one frost correction ``m`` and one defrost heat
``Q_defrost`` for the whole charge. At −7 °C in the chart it crosses the nameplate duty below the
cut-out, so the duty starts to fall a little earlier.

.. dropdown:: The line of a frosting coil against a steady solve

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   With a frosting outdoor coil a dynamic run takes the heat on the limit as the mean over frosting
   and defrost, with one frost correction ``m`` and one defrost heat ``Q_defrost`` held over the
   whole stretch: again a straight line in the tank temperature, ``m K_tank_hx (T_reach − T) −
   Q_defrost``. With the default frost correction
   (``DefrostModel(coil_temperature="evaporating")``) that line can lie below what
   ``analyze_steady`` delivers (R32 15 kW, −7 °C outdoor, the middle of the stretch at 60.14 °C:
   8,592 W on the line, where ``analyze_steady`` asked for 15 kW delivers 8,829 W and asked for
   8,800 W delivers all of it).

The same charge over time
=========================

The charge of the chart at 15 °C outdoor, as a run of one hour from 50 °C:

.. code-block:: python

   import numpy as np
   import tmhp

   start_C, outdoor_C = 50.0, 15.0
   boiler = tmhp.AirSourceHeatPumpBoiler(
       ref="R32",
       T_tank_w_lower_bound=60.0,
       T_tank_w_upper_bound=63.0,
       condensing_limit_control="reduce_duty",
   )
   run = boiler.analyze_dynamic(3600, 60, start_C, np.zeros(60), np.full(60, outdoor_C))

   print(f"Warmest tank      {run['T_tank_w [°C]'].max():.2f} °C")
   print(f"At reduced duty   {run['reduced_duty_fraction [-]'].sum() * 60:.0f} s")
   print(f"Ended by          {run['hp_stop_reason'].dropna().unique()[0]}")

.. code-block:: text

   Warmest tank      62.83 °C
   At reduced duty   378 s
   Ended by          condensing_limit

The run also ends with a ``tmhp.OperatingLimitWarning``: it counts 55 of the 60 steps as run below the
request. They are the minutes at reduced duty and the hold at the charging limit after them, not a
fault.

.. chart:: run-chart
   :data: charge-over-time
   :name: charge-over-time-chart
   :alt: Tank and condensing temperature and heat to the tank over the first 15 minutes of the charge. The condensing temperature rises with the tank to 65 °C and stays there while the duty falls from 15 to 4.7 kW and the tank warms from 58.0 to 62.8 °C. With the plain stop the tank stays below 58 °C.

   The first 15 minutes of that run. On the limit the condensing temperature stands still and the duty
   falls as the tank warms.

.. list-table:: The hour of the run, against the same boiler with ``"stop"``
   :name: charging-hour
   :header-rows: 1
   :widths: 30 30 40

   * - Quantity
     - ``"stop"``
     - ``"reduce_duty"``
   * - Set points
     - 55.0–58.0 °C, lowered with a warning
     - 60–63 °C, as asked
   * - Warmest tank
     - 57.99 °C
     - 62.83 °C
   * - Heat to the tank
     - 1.405 kWh
     - 2.297 kWh
   * - Electricity
     - 0.417 kWh
     - 0.714 kWh
   * - Heat over electricity
     - 3.37
     - 3.22

Where the charge ends
=====================

At reduced duty the charge ends at the first of these:

1. **The upper set point.** The compressor stops as on any charge.
2. **The charging limit**, the tank temperature at which the condensing limit leaves the smallest duty
   the compressor can run at continuously: ``T_reach − Q_min / K_tank_hx``. The row reads
   ``hp_stop_reason == "condensing_limit"``.
3. **100 °C**, for a refrigerant whose limit lies above about 101 °C (``"boiling_limit"``).

.. list-table:: Charging limit of the 15 kW R32 ASHPB
   :name: charging-limits-by-outdoor-air
   :header-rows: 1
   :widths: 25 25 25 25

   * - Outdoor air
     - Smallest duty
     - Charging limit
     - With the dry coil
   * - −7 °C
     - 2.3 kW
     - 63.70 °C
     - 63.72 °C
   * - 7 °C
     - 3.9 kW
     - 63.20 °C
     - 63.30 °C
   * - 15 °C
     - 4.7 kW
     - 62.83 °C
     - 63.04 °C
   * - 35 °C
     - 7.6 kW
     - 61.43 °C
     - 62.28 °C

Warmer air gives the compressor denser suction gas, so more duty at its lowest speed, and the limit is
met at a colder tank. Each step uses the limit of its own source state. The set points are lowered
once, at construction, to the charging limit of one reference state (``charge_limit_reference_C``):
the rating point's 7 °C outdoor air for ASHPB, a source at ``Ts`` for GSHPB and WSHPB. An upper set
point above 63.20 °C is therefore lowered for this unit, with a warning, whatever the weather.

While the call for heat stands at the charging limit, the compressor does one of four things:

- *It holds the tank there*, on for a share of each step (``runtime_fraction [-]``). The run counts one
  start for the whole hold.
- *It rests and restarts*, if the boiler has a minimum rest time (``min_off_time_s``). Each restart is
  a counted start.
- *It runs on*, if a draw takes more than the smallest duty. The tank cools until the limit leaves the
  duty the draw takes, and settles there.
- *It waits*, if the tank is already warmer than the charging limit, because the source warmed or a
  collector heated it. Once the tank has cooled to the limit, it is held.

.. dropdown:: How the smallest duty and the charging limit are found

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   The compressor has a smallest duty it runs at continuously: its speed floor, or the envelope's
   lower side where the discharge runs too hot at low speed
   (:func:`tmhp.compressor_envelope.smallest_continuous_duty`; the probe is the lowest rung of the
   duty reduction's ladder, 10 % of the nameplate, so the floor is the one ``analyze_steady`` has:
   the least duty its search finds the speed floor to deliver, ``Q_min [W]`` of the probe's off
   row, or the smallest duty above a probe the discharge limit refuses).

   The charging limit is the tank temperature at which that duty meets the line of *The limit as a
   duty*: ``T_reach − Q_min / K_tank_hx`` without frost, ``T_reach − (Q_min + Q_defrost) / (m
   K_tank_hx)`` on a frosting coil's line
   (:func:`tmhp.compressor_envelope.smallest_duty_on_condensing_limit`: 62.28 °C for the R32 15 kW
   unit at 35 °C outdoor, found in three cycle solves).

   The search stays where a tank can be: for a refrigerant whose limit lies high enough (R600a in
   the 15 kW ASHPB at the rating point's 7 °C outdoor air, with ``T_cond_max`` above about 101 °C)
   the smallest duty would meet the limit above 100 °C, and the stop is then the boiling point, as
   it is without a condensing limit. A charge ends there where no other limit withholds the stretch
   first. At that outdoor air the pressure-ratio ceiling does: with ``T_cond_max = 101.5 °C`` and
   set points 98–100 °C, an hour of 600 s steps from 90 °C stops at the nameplate cut-out, 94.49 °C
   (``reduced_duty_withheld == "pressure_ratio"``). At 15 °C outdoor, with ``T_cond_max = 103 °C``,
   set points 97–100 °C and a minimum run time of 5000 s, one 2400 s step from 90 °C charges on the
   limit until the boiling point stops the compressor (``hp_stop_reason == "boiling_limit"``).

   ``Q_min`` depends on the source, so a step uses the limit of its own source, and the
   thermostat's cap is that limit at one stated reference: the rating point's outdoor air for
   ASHPB, without frost, the source at ``Ts`` for GSHPB and WSHPB (``charge_limit_reference_C``;
   :func:`tmhp.compressor_envelope.limit_tank_setpoints_to_charge_limit`).

   Where a step's own stop lies below the set point the compressor stops there while the call
   stands, and the row says ``hp_stop_reason == "condensing_limit"`` (``"boiling_limit"`` when the
   stop that acted was the boiling point: the row names the stop the step was resolved with, not
   the nameplate cut-out).

.. dropdown:: Holding, resting and settling at the charging limit, measured

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``),
   whose charging limit at 35 °C outdoor is 62.28 °C.

   Without a minimum rest time (``min_off_time_s = 0``, the default) the compressor holds the tank
   at the stop, the tank thermostat switching it at ``Q_min`` against the tank's losses. That hold
   is the limit of the thermostat's switching with no differential and no rest (the compressor runs
   at the duty it has there, never below ``Q_min``), reported as one run: ``hp_starts [-]`` counts
   the start of the hold only, ``runtime_fraction [-]`` is the share of the time the compressor is
   on, and the carried state says "running" with a phase age that counts from that start -- the
   timers describe the hold, not a compressor that has run all that time.

   With a minimum rest time that switching is not something the compressor can do, and the step
   resolves it as it happens: stop at the stop, rest for ``min_off_time_s`` while the tank cools,
   restart (a counted start), run back along the limit.

   Run time, starts and timers then describe the same compressor (R32, 35 °C outdoor, set points
   62–65 °C, kept as 62.0–63.3 °C, both minimum times 1800 s, three 1200 s steps from 61.0 °C with
   a draw of 0.6 L/min of 40 °C mixed water: 135 s to the stop at 62.28 °C, 1800 s of rest, a
   second run of 259 s; without minimum times the same case holds the tank at the stop, 786 s of
   run time from one start).

   If the tank loses more at the stop than ``Q_min`` (a draw), the compressor is not held to that
   duty: it runs on, the tank cools, the limit leaves it more, and the tank settles below the stop
   where the limit's duty is the loss (R32, 35 °C outdoor, set points 62–65 °C, three 1200 s steps
   from 61.0 °C with a draw of 6 L/min of 40 °C mixed water: the stop is 62.28 °C with 5.83 kW, and
   the tank settles at 60.1 °C, where the limit leaves 10.5 kW, with the compressor running
   throughout).

   Above the stop the compressor does not run at all, so on the limit it never delivers less than
   ``Q_min``; a tank found above the stop of its step (the source warmed, or a collector heated it,
   or the run was started there) waits until it has cooled to it, and is held from then on.

   The multi-node tanks of GSHPB, which keep ``"stop"``, hold the water around their coil as a mean
   whatever the rest time, and so does a step with reduced-duty charging withheld at its nameplate
   cut-out (it is the step of ``"stop"``).

.. dropdown:: The duty the row reports at the charging limit

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``),
   for the R32 unit at 35 °C outdoor.

   A compressor on the limit near the stop runs at its lowest speed, and the cycle there can have a
   little more than the duty it is asked for (100 parts in a million for that unit at the stop:
   asked for 5,825.81 W, its cycle delivers 5,826.39 W). The row then takes that cycle's rates --
   heat, power, flows -- at the duty asked, with the cycle's COP and states, so that the tank gets
   what the events integrated and no more: a hold stays at the stop, and the run times are those of
   the events. What bounds the excess is the 0.1 % within which a cycle counts as delivering the
   duty asked (:data:`tmhp.dynamic_context.DUTY_MATCH_RTOL`), so the rates are lowered by at most
   0.0999 %, and a cycle further off withholds the step (*Where it applies*). Heat, power and
   refrigerant flow are scaled together: heat over power is still the COP of the row, and the heat
   is the flow times the enthalpy difference of the row's states.

.. dropdown:: A step in which the tank cools to the charging limit

   The heat of the hold in that step is the one the step's closing balance needs to end at the
   stop: the loss at the stop for the whole step, less the heat the tank gave up cooling to it. It
   is taken from the boiler's own implicit tank balance, not from the straight line the events use
   for the tank's free heat, and the same number decides whether the compressor starts in that step
   at all, so that a tank whose free heat is not a straight line (a subsystem) is not left without
   a start in a step its own balance closes below the stop.

   Where that balance needs more than the compressor gives at the stop's duty in what is left of
   the step, it runs through what is left instead of cycling; the step then closes below the stop
   with the compressor running, and the next step charges on from there.

   The closing balance is asked only at a start the events give: it sets that start's heat and can
   take the start back, but a step in which the events' tank does not reach the stop has no start,
   even if the boiler's own balance would pass the stop in it. The compressor then starts at the
   beginning of the next step, as the event model has it for any switching point of a tank whose
   free heat is not a straight line, with either option.

   The events have the tank lose more while it is warmer than the stop; the implicit balance that
   sets the end-of-step temperature takes the loss of the whole step at that temperature. With this
   heat the 15 kW R32 unit at 35 °C outdoor (set points 63–66 °C, kept as 63.0–63.3 °C, a draw of
   0.6 L/min), cooling from 62.78 °C to its stop of 62.2778 °C, ends the step in which it gets
   there at the stop, and the run has one start, with 60 s, 600 s and 3600 s steps.

   That heat is the closing balance's, not the events', so it depends on the step length as that
   balance does: a long step takes the loss of the cooling at the stop's temperature, a run of
   short ones at the warmer temperatures the tank passes through. The hour of this case delivers
   3624.79, 3624.72 and 3624.72 kJ with 60, 600 and 3600 s steps -- 0.002 % apart -- and ends at
   the stop with all three.

   Where the tank reaches the stop in the last moments of a step, so that by the closing balance it
   is not there yet, the compressor starts in the next step. A step with reduced-duty charging
   withheld holds at its nameplate cut-out with the kernel of ``"stop"``, which in the same
   situation counts a second start.

Where it applies
================

The charge can follow the condensing limit only where that limit is the one in force. In cold air the
outdoor coil at its largest airflow, and then the pressure ratio, hold the compressor below the
nameplate duty before the cut-out is reached; colder still no cycle runs. Just above freezing the
frost correction leaves the cycle a fraction of a percent short of the nameplate duty, which has the
same effect.

.. chart:: range-chart
   :data: charge-verdicts
   :name: charge-verdicts-chart
   :alt: Source temperatures from −30 to 20 °C at which six boilers charge on at reduced duty. The default ASHPB does from 6 °C up and from −13 to 2 °C with R290, or −14 to 0 °C with R32; the frost correction withholds it in between, other limits in colder air. With the dry coil that gap is wider. The WSHPB does from 6 °C source water up, the GSHPB at every ground temperature from 3 °C.

   Whether a charge goes on past the cut-out, at each whole degree of the source, for the 15 kW ASHPB
   and the 8 kW WSHPB and GSHPB. In outdoor air from 20 to 45 °C it does with either refrigerant and
   either coil.

For each source state the model solves three cycles along the way: at the cut-out (the *knee* of the
path), in the middle and at the charging limit (the *stop*). If one of them does not run, misses its
duty by more than 0.1 % or names a limit other than the condensing one, reduced-duty charging is
**withheld**: the step is solved as ``"stop"`` solves it, and ``reduced_duty_withheld`` names the
limit. The set points stay where they are, so the call for heat stands and is not met until the source
changes.

.. dropdown:: The check and its values

   The R32 figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   The events take the condensing limit's duty for the whole stretch from the nameplate cut-out
   (the knee) to the stop. That is the tank's path only where the condensing limit is the limit
   that governs that stretch. With a cold source another one can hold the compressor below it --
   the source fluid's freezing limit, the pressure-ratio ceiling, the outdoor coil at its largest
   airflow, a discharge-temperature ceiling, the compressor's own speed ceiling -- and a step
   integrated along the condensing limit would then credit the tank with heat the cycle does not
   deliver.

   So the stretch is qualified before it is used, once per source state
   (:func:`tmhp.compressor_envelope.condensing_stretch`): the step's cycle is solved at the knee,
   at the middle of the stretch and at the stop, each time asked for the duty of the straight line
   there (*The limit as a duty*; with a frosting coil, the line with its one frost correction). The
   stretch qualifies if all three run, deliver that duty to 0.1 %
   (:data:`tmhp.dynamic_context.DUTY_MATCH_RTOL`; where the condensing limit governs, the R32 15 kW
   unit at −7, 15 and 35 °C outdoor delivers 1.000000 of the duty asked at the knee and the middle,
   and 1.000100 at the stop, where its compressor runs at its speed floor) and name no limit but
   the condensing one.

   The source state is the one the smallest duty is found for, and the verdict is kept with it: the
   outdoor air for ASHPB, the source water for WSHPB, the ground as the step finds it for GSHPB
   (every step that gets to the limit). That verdict depends on the machine and its source state
   alone -- not on the step, and not on where in the stretch the tank is. Whether a given step of a
   qualified source state is withheld also depends on the step itself, through the check of its own
   cycles described below.

   Where the stretch does not qualify, reduced-duty charging is **withheld** for that step. The
   step is then solved exactly as ``"stop"`` solves it: the same call of the kernel with the
   nameplate cut-out, the same cycle solves, the same heat, electricity and labels. The thermostat
   band is not changed (it stays the one the model was built with), so a call for heat above the
   nameplate cut-out stands and is not met while the source state lasts.

   Two keys say what happened: ``reduced_duty_fraction [-]`` is 0, and ``reduced_duty_withheld``
   names what withheld the charging on every row in which the nameplate cut-out then acted (the
   compressor stopped at it, or stayed off above it; ``hp_stop_reason == "condensing_limit"``). The
   name is the ``capacity_binding`` of the first of the three cycles that was held below the
   limit's duty (for example ``"source_fluid_freezing"``, ``"pressure_ratio"``, ``"outdoor_coil"``,
   ``"discharge_temperature"``; ``"compressor"`` for the speed ceiling), or the ``failure_reason``
   of the first that did not run (for example ``"source_fluid_freezing"``,
   ``"discharge_temp_above_max"``); ``"no_smaller_duty"`` where no continuous duty below the
   nameplate runs at all.

   On every other row the key is ``None``. That includes every row whose stop was the boiling point
   (``hp_stop_reason == "boiling_limit"``): a machine whose nameplate duty meets the condensing
   limit at or above 100 °C (the WSHPB with R600a and ``T_cond_max = 108 °C``: nameplate cut-out
   101.0 °C) never gets to that limit, its steps are those of ``"stop"``, and nothing is asked
   about a stretch or withheld.

.. dropdown:: What withholds it, degree by degree

   Which source states those are depends on the machine. The verdict is the stretch check's, so it
   depends on the machine and the source state alone, not on the step, the tank temperature or the
   set points. The tables below give it for the default machines on the default compressor map at
   every whole degree of the source in the range named; the ASHPB has the default wet outdoor coil
   and frost correction at the default outdoor humidity of 84 %
   (``tests/test_docs_limits_operating_page.py`` solves the degrees on both sides of each edge).
   They say nothing about temperatures outside those ranges or about other humidities. With the dry
   outdoor coil (``outdoor_wet_coil=False``) the edges are others; the second table gives them.

   .. list-table:: The 15 kW ASHPB, outdoor air from −30 to 45 °C
      :name: charging-verdicts-ashpb
      :header-rows: 1
      :widths: 40 30 30

      * - verdict
        - R290
        - R32
      * - qualifies
        - 6 to 45 °C, −13 to 2 °C
        - 6 to 45 °C, −14 to 0 °C
      * - withheld, ``"condensing_temperature"``
        - 3 to 5 °C
        - 1 to 5 °C
      * - withheld, ``"pressure_ratio"``
        - −20 to −16 °C
        - −22 to −17 °C
      * - withheld, ``"outdoor_coil"``
        - −15 to −14 °C
        - −16 to −15 °C
      * - withheld, ``"pr_above_max"`` (no cycle at the knee)
        - −30 to −21 °C
        - −30 to −23 °C

   Between 1 and 5 °C it is the frost correction that withholds the charging: at the knee the cycle
   reaches the condensing limit at 14.97 to 14.98 of the 15 kW, more than 0.1 % short of the
   nameplate duty, so the limit it names is the condensing one. With ``defrost=False`` both units
   qualify at every whole degree from −3 to 7 °C. In colder air the outdoor coil at its largest
   airflow holds the knee cycle below the nameplate duty (13.7 kW for R290 at −14 °C, 14.5 kW for
   R32 at −15 °C), and colder still the pressure ratio at its ceiling does (10.2 kW for R290 at −16
   °C, 11.3 kW for R32 at −17 °C). Colder than that no cycle runs at the knee, and the verdict is
   that cycle's ``failure_reason``, ``"pr_above_max"``. Below the cut-out the pressure ratio then
   stops the compressor or keeps it off, and whether the tank gets to the cut-out first depends on
   the step. The R32 unit at −23 °C, set points 60–62 °C, one hour from 50 °C without a draw, stops
   at 57.38 °C in 60 s steps, and its rows carry that ``failure_reason`` and no
   ``reduced_duty_withheld``; in 300 s steps it reaches the cut-out of 57.99 °C, and the rows on
   which the cut-out acted have ``reduced_duty_withheld == "pr_above_max"``. So has a tank above
   the cut-out, where the compressor stays off while the call stands.

   The table gives the verdict of each whole degree from −30 to 45 °C outdoor for two 15 kW units
   with the dry coil (frost and defrost on, as by default); temperatures outside that range are not
   covered.

   .. list-table:: Reduced-duty charging of the 15 kW units with the dry coil, by outdoor temperature
      :name: charging-verdicts-dry-coil
      :header-rows: 1
      :widths: 40 30 30

      * - Verdict
        - R290, set points 70–72 °C
        - R32, set points 60–62 °C
      * - qualifies
        - 6 to 45 °C, −12 to −1 °C
        - 6 to 45 °C, −13 to −3 °C
      * - withheld, ``"condensing_temperature"``
        - 3 to 5 °C, 0 to 1 °C
        - 1 to 5 °C
      * - withheld, ``"compressor"``
        - 2 °C
        - −2 to 0 °C
      * - withheld, ``"pressure_ratio"``
        - −13 °C, −20 to −16 °C
        - −14 °C, −22 to −17 °C
      * - withheld, ``"outdoor_coil"``
        - −15 to −14 °C
        - −16 to −15 °C
      * - no run (``"pr_above_max"``)
        - −30 to −21 °C
        - −30 to −23 °C

   Between −2 and 5 °C it is the frost correction that withholds it: the condensing limit binds the
   frost-free cycle, and with ``defrost=False`` both units qualify at every whole degree from −3 to
   7 °C.

   Colder still, no cycle runs at the envelope stop. A tank just below the stop then has rows with
   ``failure_reason == "pr_above_max"`` and no ``reduced_duty_withheld``; a tank above it, where
   the compressor stays off while the call stands, has ``reduced_duty_withheld == "pr_above_max"``.

   .. list-table:: The 8 kW R290 WSHPB and GSHPB
      :name: charging-verdicts-wshpb-gshpb
      :header-rows: 1
      :widths: 36 24 40

      * - machine (source, range)
        - qualifies
        - withheld
      * - WSHPB (source water, 2 to 30 °C)
        - 6 to 30 °C
        - 2 to 5 °C (``"source_fluid_freezing"``: 6.0 of 8 kW at the knee at
          5 °C, 3.1 kW at 4 °C, no cycle at 3 °C)
      * - GSHPB (undisturbed ground, 3 to 20 °C)
        - 3 to 20 °C
        - none

   The qualification is strict about the knee. A compressor that falls short of the nameplate duty
   there by more than 0.1 % at its speed ceiling withholds the charging (``"compressor"``),
   although only the lower end of the stretch is affected. With the default ceiling of 120 rev/s
   that does not occur for the machines above: the knee cycle runs at 113.6 rev/s at most (R290 at
   −13 °C), and in colder air the outdoor coil and the pressure ratio hold it first. It does occur
   for a compressor given a lower ceiling (``rps_max``): the 15 kW R290 unit with 100 rev/s is
   withheld as ``"compressor"`` from −14 to −8 °C (14.7 kW at the knee at −8 °C), with 110 rev/s
   from −13 to −12 °C (14.8 kW at −12 °C); in colder air the outdoor coil and then the pressure
   ratio hold it. The reason for the strictness is the step size. Below the tank temperature at
   which the ceiling's duty meets the condensing limit a step has one duty for its whole full-duty
   stretch, the one its cycle delivers at that stretch's mean, while the ceiling's duty falls as
   the tank warms. A knee accepted there would make the time on the limit and the electricity of a
   charge depend on the length of the steps.

.. dropdown:: What the option adds, and five withheld cases against the plain stop

   What qualifying adds, against a ``"stop"`` model built with the same set points (which it caps
   at the cut-out), one hour from 50 °C without a draw in 60 s steps, set points 60–62 °C for R32
   and 70–72 °C for R290: with outdoor air, source water or undisturbed ground at 10 °C the charge
   goes on to the upper set point, and the hour ends 4.0 K warmer and delivers 0.71 kWh more (15 kW
   units) or 0.47 kWh more (8 kW units). Where the stretch ends below the upper set point, as in
   warm air, it adds less: the R32 unit at 40 °C outdoor stops at the end of the stretch, 60.94 °C,
   and ends the hour 3.2 K warmer with 0.56 kWh more. Where it is withheld the run differs from
   that ``"stop"`` model only by the band it keeps. Where the compressor gets to the cut-out the
   call stands, and the compressor holds the tank there instead of letting it cool: 0.01 to 0.04
   kWh more. Where it does not (``"pr_above_max"``, and source water at 3 °C), the two runs differ
   by less than 0.0001 kWh in heat and in electricity.

   Measured without a draw of hot water (``dhw_usage_schedule`` zero throughout). The ASHPB cases
   are the 15 kW R32 boiler with the default wet outdoor coil, one hour from 57.5 °C; the WSHPB
   case is the default 8 kW R290 boiler. Each of these source states gives the rows of a ``"stop"``
   model with the same band, in every column of those rows and with no tolerance; the band is set
   on that model after it is built, because ``"stop"`` caps set points above the cut-out at
   construction (``tests/test_reduced_duty_charge.py``,
   ``tests/test_docs_limits_operating_page.py``):

   - outdoor −15 °C, set points 60–62 °C. At the knee (56.8 °C) the outdoor
     coil, at the fan's largest airflow, lets the cycle deliver 14.5 of the
     15 kW the condensing limit would leave, so ``reduced_duty_withheld ==
     "outdoor_coil"``. The compressor runs to the nameplate cut-out and holds
     the tank there, 35.5 to 35.6 s of run time in the hour: 57.99 °C,
     0.1296 kWh of heat and 0.081 kWh of electricity, the same to the last digit
     shown with 60 s, 600 s and 3600 s steps;
   - outdoor −17 °C, set points 60–62 °C: at the knee (56.9 °C) the pressure
     ratio is at its ceiling ``PR_cycle_max`` of 11 and the cycle delivers
     11.3 kW (``"pressure_ratio"``); 57.99 °C, 0.1296 kWh and 0.081 kWh at the
     three step sizes;
   - outdoor −7 °C with ``T_dis_max = 115 °C``, set points 61–63.3 °C: the
     discharge limit holds the cycle at the knee at 11.5 kW
     (``"discharge_temperature"``); 57.99 °C, 0.1296 kWh and 0.071 kWh at the
     three step sizes;
   - outdoor −7 °C with a compressor ceiling of 80 rev/s (``rps_max=80``), set
     points 60–62 °C: at its ceiling the compressor delivers 13.2 kW at the knee
     (``"compressor"``); 57.99 °C, 0.1296 kWh and 0.073 kWh at the three step
     sizes;
   - the 8 kW R290 WSHPB with source water at 4 °C and
     ``T_dis_max = None``, set points 75–76 °C (kept as 71.8–72.8 °C, the charging limit at the
     reference source), ten minutes from 68.1 °C: the source water's freezing
     limit leaves 3.1 of 8 kW at the knee (``"source_fluid_freezing"``), and the
     compressor stays off above the cut-out of 68.0 °C in 60 s steps and in one
     step alike. With source water at 3.1 °C no cycle runs at the knee, and the
     key carries the cycle's ``failure_reason``, also
     ``"source_fluid_freezing"``.

.. dropdown:: A limit between the three cycles: the charge then depends on the step

   The check samples three points. A limit that acts only strictly between two of them is not seen;
   the rule assumes that a limit which leaves the knee, the middle and the stop alone leaves the
   stretch between them alone. A check of each step stands behind that assumption, so that no row
   is credited with heat its cycles did not deliver and no step under another limit is recorded as
   reduced-duty charging: the cycles a step on the limit solves anyway -- one at the mean of its
   full-duty stretch, one at the mean of its stretch on the limit -- are read as the three
   qualification cycles are. Each has to deliver the duty the events took there (the nameplate
   duty, the limit's duty) to the same 0.1 %, and to name no limit but the condensing one in
   ``capacity_binding``. A step in which one does not, because it has no operating point or another
   limit holds it, is withheld the same way, with ``reduced_duty_withheld == "cycle"`` where the
   stretch itself had qualified.

   That goes for a full-duty cycle that fails outright too: whether the compressor runs in that
   step, and with which cycle, is then what ``"stop"`` resolves (its own solves at its own mean and
   run time, and at the start of the run where the cycle has no operating point at that mean).

   None of the charges of the default machines measured here needed it (delivered over asked:
   1.000000 where the compressor runs above its speed floor, and 1.000100 where it runs at the
   floor: at the stop, and on the first run of the case with a minimum rest, whose mean water
   temperature, 61.69 °C, lies below the stop).

   That second check is made at the means of the step's own stretches, and those move with the step
   length and with the tank temperature the step starts from. So where the assumption fails -- a
   limit that acts only between the three sampled tank temperatures -- the charge **depends on the
   step size**: a step is withheld if its cycle lands where that limit acts, and charges on the
   condensing limit if it lands elsewhere.

   A constructed case (default R290 WSHPB with ``T_dis_max = 92.408 °C`` and a compressor whose
   efficiency dips around 35 rev/s: ``eta_ov = (0.8 - 0.4 exp(-((rps - 35) / 3) ** 2)) (1 -
   f_loss)`` with the map's ``f_loss`` (``tests/test_reduced_duty_charge.py``); set points 72–73
   °C, kept as 72.00–72.85 °C; source water 16 °C, no draw, one hour from 68.95 °C): at the knee
   (67.99 °C, 49.5 rev/s), the middle (70.42 °C, 30.9 rev/s) and the stop (72.86 °C, 15.0 rev/s)
   the cycle delivers the condensing limit's 8,000, 5,224 and 2,447 W, and the stretch qualifies.

   Between the knee and the middle, where the compressor would run at about 33 rev/s, the cycle is
   held below that duty (seen at the points the steps solved, 69.24 to 69.41 °C; ``capacity_binding
   == "source_heat_exchanger"``). With 60 s steps the first step's stretch on the limit has its
   mean at 69.41 °C, is asked for 6,376 W and delivers 6,217 W, and the step is withheld
   (``reduced_duty_withheld == "cycle"``, the row of ``"stop"`` with the same band: the compressor
   stays off above the nameplate cut-out). The tank cools a little in each such step, and after 34
   of them the step's cycle is clear of the limit and the charge runs. Steps of 600 s and 3600 s
   have their means elsewhere and charge at once:

   .. list-table::
      :header-rows: 1
      :widths: 16 20 20 22 22

      * - steps
        - tank after the hour
        - heat
        - electricity
        - rows withheld
      * - 60 s
        - 72.73 °C
        - 0.4835 kWh
        - 0.2039 kWh
        - 34 of 60
      * - 600 s
        - 72.52 °C
        - 0.4605 kWh
        - 0.1873 kWh
        - 0 of 6
      * - 3600 s
        - 72.52 °C
        - 0.4605 kWh
        - 0.1873 kWh
        - 0 of 1

   That is 0.21 K, 4.8 % of the heat and 8.1 % of the electricity between 60 s steps and the longer
   ones, against 0.02 K, 0.05 % and 0.4 % for the default WSHPB, on whose charge the condensing
   limit governs throughout.

   Every row is still consistent in itself -- none is credited with heat its cycle did not deliver,
   and each withheld row is the row of ``"stop"`` -- but the run as a whole is not the same run at
   two step sizes, and none of them follows the unit along the limit that actually holds it there.
   The rows do not identify the situation.

   On the 60 s rows ``reduced_duty_withheld`` is ``"cycle"``, and that value says only that a cycle
   did not run as required and gave no name of its own. It is written for a step of a qualified
   stretch whose own cycle -- on the limit, or at the full duty below the knee -- has no operating
   point, names another limit, or misses the duty the events took by more than 0.1 % either way:
   less, as here, or more, as a compressor at its speed floor does beyond the bound given under
   *Where the charge ends*. It is also written where the stretch itself did not qualify because one
   of its three cycles did not run without a ``failure_reason``, or carries ``"cycle"`` as its
   ``capacity_binding``. So the value proves neither that the stretch qualified nor that a limit
   lies between the sampled points; here both were established by solving the cycles (the three of
   the check, and the step's own with what it was asked, what it delivered and its
   ``capacity_binding``).

   And the 600 s and 3600 s rows say nothing at all, because their cycles did not land on the
   limit: a run without that value is not shown to be free of one
   (``tests/test_reduced_duty_charge.py`` pins this case). More sampling points would move the gap,
   not close it, because the model does not follow another limit inside the step (*What it does not
   cover*).

The row
=======

.. list-table::
   :class: stack-narrow
   :header-rows: 1
   :widths: 36 32 32

   * - Result key
     - Step on the condensing limit
     - Step with the option withheld
   * - ``reduced_duty_fraction [-]``
     - Share of the step on the limit
     - 0
   * - ``reduced_duty_withheld``
     - ``None``
     - What withheld it, for example ``"outdoor_coil"``
   * - ``capacity_binding``
     - ``"condensing_temperature"``
     - As with ``"stop"``
   * - ``hp_stop_reason``
     - ``"condensing_limit"`` once the charging limit is reached
     - ``"condensing_limit"``, at the cut-out

Like any step run below the request, a step on the limit has ``capacity_clamped == "max"``.

.. dropdown:: What a step with both duties averages

   A step with both stretches reports the run-time-weighted mean of their two cycles for every rate
   (heat, power, flow), ``cop_ref`` and ``cop_sys`` as the ratios of those means, and the state
   quantities (temperatures, pressures, speed) of the stretch that ran longer
   (:func:`tmhp.dynamic_context.merge_running_rows`). ``reduced_duty_fraction [-]`` is the part of
   the step run on the limit; ``capacity_clamped``, ``capacity_binding ==
   "condensing_temperature"``, ``Q_max [W]`` (the mean running duty) and ``Q_request [W]`` are
   written as on any reduced step, so the end-of-run summary counts these steps as run below the
   request. ``reduced_duty_withheld`` is ``None`` on such a row; a row with reduced-duty charging
   withheld is the row of ``"stop"`` with that key set (*Where it applies* above).

Choosing the control
====================

``"stop"``, the default, is a fixed-speed unit that its high-pressure switch stops, or a hot-water
controller whose highest heat-pump tank temperature is the cut-out. ``"reduce_duty"`` is the
high-pressure limiting of an inverter unit, whose controller lowers the compressor's frequency while
the condensing pressure stands at its limit. The option takes that as a continuous duty, and starts at
the limit itself. Before you choose it, weigh:

- **A cold spell can break the charge.** The default 15 kW R290 unit with set points of 70 and 72 °C,
  one hour from 60 °C, takes the tank to 72.00 °C at −13 °C outdoor. At −14 °C it stops at 67.99 °C,
  because the outdoor coil then holds the compressor.
- **The end is not a catalogue figure.** It has not been compared with the highest leaving water
  temperatures that manufacturers publish by outdoor temperature.
- **Neither option has a booster heater.** Real units heat a tank above the heat pump's reach with an
  electric one. Here the set point is lowered with a warning, and the results leave that heat out.
- **A run takes several times as long to compute** if its steps reach the limit.
- **A GSHPB with a stratified or hybrid tank refuses it.** The water around its coil has a cut-out of
  its own, at which the compressor already holds it.

.. dropdown:: Two manufacturers' controls

   The controller of the Daikin ERQ lowers the compressor's frequency limit in steps above 3.04 MPa
   and releases it when the pressure falls (service manual). Mitsubishi City Multi units lower the
   frequency every 30 s while the high pressure is above its limit. The "HP MAX" setting of Daikin
   Altherma controllers is a highest heat-pump tank temperature, as ``"stop"`` has it. No data was
   found on the margin between the pressure at which a controller starts limiting and that of its
   high-pressure switch; the option has no such margin.

Inside the step
===============

Above the cut-out the tank approaches ``T_reach`` with the time constant ``C_tank / K_tank_hx``: 295 s
for the default 151 L tank of a 15 kW unit. One cycle's heat applied over an hour would carry it far
past the limit. The thermostat inside the step (:func:`tmhp.dynamic_context.simulate_thermostat_step`)
therefore integrates the charge exactly between its events, the cut-out and the charging limit among
them, and an hour in steps of 60 s, 600 s or 3600 s gives the same charge. The exception is a tank
that loses a large part of the compressor's heat: with either option it needs short steps.

.. dropdown:: The error against a fine-step integral

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   The in-step thermostat (:func:`tmhp.dynamic_context.simulate_thermostat_step`, ``duty_limit``)
   already integrates a linear tank equation exactly between its events. The stretch on the limit
   is one more linear equation, so it is integrated exactly too, with the knee (the cut-out) as an
   event.

   Within that event model -- the free heat ``P(T)`` a straight line in the tank temperature, the
   condensing limit the one that governs the stretch (checked per source state at three tank
   temperatures; *Where it applies* below has the check and the case it does not see) -- the run
   time and the heat of a step are exact whatever the step: on an hour's charge of the R32 15 kW
   unit (15 °C outdoor, from 50 °C, set points 60–62 °C, no draw), 60 s, 600 s and 3600 s steps
   give the same run time to the second and the same heat to 0.01 %.

   One stretch is deliberately not the events': the hold of a step in which the tank first cooled
   to the stop takes its heat from the balance that closes the step, and so depends on the step
   length (*Where the charge ends*; 0.002 % of the heat of an hour in the case measured there).

   That is a statement about the events, not about every tank. The tank temperature a step ends at
   does not come from them: as on every step of either option it is one implicit solve of the tank
   balance with the step's mean heat and the loss at the end-of-step temperature. The two agree as
   far as the loss changes little over a step, which is the kernel's property and the same with
   ``"stop"``. Against a fine-step integral that uses nothing of the event model (R32 15 kW, 15 °C
   outdoor, 20 minutes from 50 °C, steps of 60, 600 and 1200 s;
   ``tests/test_reduced_duty_charge.py``):

   .. list-table::
      :header-rows: 1
      :widths: 34 33 33

      * - tank loss coefficient (``C_tank / UA``)
        - ``"stop"``
        - ``"reduce_duty"``
      * - 1.15 W/K, the default (153 h)
        - 0.003 K, 0.01 % of heat
        - 0.006 K, 0.004 %
      * - 4.6 W/K (38 h)
        - 0.010 K, 0.01 %
        - 0.022 K, 0.02 %
      * - 76.65 W/K (2.3 h)
        - 0.12 K, 0.3 %
        - 0.22 K, 1.8 %

   On the limit the duty itself follows the tank temperature, so a difference in the temperature a
   step ends at carries into the next step's heat; a tank that loses a large part of the
   compressor's heat (the last row: 3 of 15 kW) needs short steps with either option.

Electricity
===========

A step that spends time on the limit solves one more cycle, at the mean tank temperature of that
stretch and the duty the limit leaves there, and takes its power for the whole stretch. Over a charge
from 50 °C, 3600 s steps give 0.1 to 0.6 % less electricity than 60 s steps.

.. dropdown:: Where that difference comes from, and what the solves cost

   The figures of the R32 unit are for the dry outdoor coil (``outdoor_wet_coil=False``) unless they name a
   frosting one.

   Along the stretch on the limit the condensing pressure is the limit's; only the duty changes,
   from ``hp_capacity`` down to ``Q_min``. A step that spends time there solves one more cycle, at
   the stretch's mean tank temperature and the limit's duty at it -- which is the stretch's mean
   duty exactly, the limit being linear in the tank temperature. That is the midpoint rule in the
   one variable that varies, as the full-duty stretch is the midpoint rule in the tank temperature.

   Its error is the curvature of the power over the duty (the power is close to linear in it:
   0.33–0.36 W per W from 15 to 5 kW for the R32 unit at 15 °C outdoor) times the spread of the duty inside one
   step. Measured on a whole charge from 50 °C, 3600 s against 60 s steps: −0.11 % (ASHPB R32 at 15
   °C outdoor), −0.40 % (the same with a frosting coil at 0 °C), −0.58 % (GSHPB R290), −0.39 %
   (WSHPB R290).

   A step that does not reach the cut-out is solved exactly as with ``"stop"``. One that does costs
   one cycle per stretch (two for a step with both, as observed on the four charges above), and the
   first such step of a source state also pays for the stretch: the cycle at the knee, then the
   search for the smallest duty (usually three solves; more where a trial the limit refuses is
   retried half-way back, or where the envelope refuses the probe from below and the smallest duty
   is itself searched), then the cycles at the middle and at the stop. ASHPB and WSHPB keep the
   result per source state; GSHPB, whose source is the ground as the step finds it, pays it in
   every step that gets to the limit. A stretch that fails at the knee costs that one cycle and no
   search, and its steps then cost what ``"stop"`` costs.

What it does not cover
======================

Where another limit than the condensing one governs somewhere between the cut-out and the
charging limit, the charge ends at the cut-out, although ``analyze_steady`` and a real inverter
unit would go on at the duty that other limit leaves. That duty is not followed inside a step:
it is not a straight line in the tank temperature, and it can end abruptly. With a frosting
outdoor coil the limit binds the frost-free cycle, and the frost state is that of the nameplate
duty, as on every step. ``analyze_steady`` itself is not changed by the option.
