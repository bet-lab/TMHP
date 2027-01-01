.. _reduced-duty-charging:

================================
Charging at the condensing limit
================================

A boiler that keeps its nameplate duty has to stop charging at the *cut-out*, the tank temperature at
which its cycle condenses at the limit. An inverter unit lowers its duty there and goes on. A dynamic
run of an ASHPB, a WSHPB or a GSHPB with a lumped tank does the same: the charge ends at the set point,
or where the limit leaves less than the smallest duty the compressor can hold. In some cold source
states another limit holds the compressor first; the reduced duty is then withheld, and the charge ends
at the cut-out, or at a colder tank if no cycle runs up to it.

``condensing_limit_control="stop"`` ends every charge at the cut-out, as a fixed-speed unit does. The
default is ``"reduce_duty"``. A GSHPB with a stratified or hybrid tank always stops.

.. chart:: xy-chart
   :data: charge-path
   :name: charge-path-chart
   :alt: Heat to the tank against tank temperature for one charge, with switches for the outdoor temperature and the control. At 15 °C outdoor the duty stays at 15 kW up to the cut-out at 58.0 °C, then falls along the condensing limit and ends at 62.8 °C, where it meets the smallest continuous duty of 4.8 kW. With the plain stop the charge ends at the cut-out.

   One charge of the 15 kW R32 ASHPB: set points of 60 and 62.9 °C, no draw, from 52 °C. The dot is its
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
``Q_defrost`` for the whole charge. The tank temperature at which the line leaves the nameplate duty,
the *knee* of the path, is then below the cut-out, and the duty starts to fall a little earlier: at
66.7 °C instead of 68.0 °C for the default R290 unit at −7 °C outdoor.

.. dropdown:: The line of a frosting coil against a steady solve

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   With a frosting outdoor coil a dynamic run takes the heat on the limit as the mean over frosting
   and defrost, with one frost correction ``m`` and one defrost heat ``Q_defrost`` held over the
   whole stretch: again a straight line in the tank temperature, ``m K_tank_hx (T_reach − T) −
   Q_defrost``. Without frost the knee is the cut-out. With frost it lies below it: at 56.39 °C against
   57.99 °C for the 15 kW R32 unit with the default wet coil at 3 °C outdoor.

   With the default frost correction (``DefrostModel(coil_temperature="evaporating")``) the line can
   lie below what ``analyze_steady`` delivers
   (R290 15 kW, −3 °C outdoor, the middle of the stretch at 70.12 °C: 8,541 W on the line, where
   ``analyze_steady`` asked for 15 kW delivers 8,596 W and asked for 8,570 W delivers all of it).

The same charge over time
=========================

The charge of the chart at 15 °C outdoor, as a run of one hour from 50 °C:

.. code-block:: python

   import numpy as np
   import tmhp

   start_C, outdoor_C = 50.0, 15.0
   boiler = tmhp.AirSourceHeatPumpBoiler(ref="R32", T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.9)
   run = boiler.analyze_dynamic(3600, 60, start_C, np.zeros(60), np.full(60, outdoor_C))

   print(f"Warmest tank      {run['T_tank_w [°C]'].max():.2f} °C")
   print(f"At reduced duty   {run['reduced_duty_fraction [-]'].sum() * 60:.0f} s")
   print(f"Ended by          {run['hp_stop_reason'].dropna().unique()[0]}")

.. code-block:: text

   Warmest tank      62.75 °C
   At reduced duty   367 s
   Ended by          condensing_limit

The run also ends with a ``tmhp.OperatingLimitWarning``: it counts 55 of the 60 steps as run below the
request. They are the minutes at reduced duty and the hold at the charging limit after them, not a
fault.

.. chart:: run-chart
   :data: charge-over-time
   :name: charge-over-time-chart
   :alt: Tank and condensing temperature and heat to the tank over the first 15 minutes of the charge. The condensing temperature rises with the tank to 65 °C and stays there while the duty falls from 15 to 4.8 kW and the tank warms from 58.0 to 62.8 °C. With the plain stop the tank stays below 58 °C.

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
     - 55.1–58.0 °C, lowered with a warning
     - 60–62.9 °C, as asked
   * - Warmest tank
     - 57.99 °C
     - 62.75 °C
   * - Heat to the tank
     - 1.405 kWh
     - 2.284 kWh
   * - Electricity
     - 0.406 kWh
     - 0.720 kWh
   * - Heat over electricity
     - 3.46
     - 3.17

Where the charge ends
=====================

At reduced duty the charge ends at the first of these:

1. **The upper set point.** The compressor stops as on any charge.
2. **The charging limit**, the hottest tank at which the compressor still runs at the duty the
   condensing limit leaves: ``T_reach − Q_min / K_tank_hx`` without frost. ``Q_min`` is the duty at the
   lowest speed, or a larger one at which the discharge reaches its temperature limit first. The row
   reads ``hp_stop_reason == "condensing_limit"``.
3. **100 °C**, for a refrigerant whose limit lies above about 101 °C (``"boiling_limit"``).

.. list-table:: Charging limit of the 15 kW R32 ASHPB
   :name: charging-limits-by-outdoor-air
   :header-rows: 1
   :widths: 25 25 25 25

   * - Outdoor air
     - Smallest duty
     - Charging limit
     - With the dry coil
   * - 0 °C
     - 6.0 kW
     - 61.56 °C
     - 61.49 °C
   * - 5 °C
     - 4.1 kW
     - 62.65 °C
     - 62.54 °C
   * - 9 °C
     - 4.1 kW
     - 63.07 °C
     - 63.06 °C
   * - 15 °C
     - 4.8 kW
     - 62.75 °C
     - 62.99 °C
   * - 35 °C
     - 8.0 kW
     - 61.28 °C
     - 62.14 °C

The charging limit of this unit is highest at 9 °C outdoor. In warmer air the lowest speed sets it: the
suction gas is denser, so the compressor has more duty at that speed, and the limit is met at a colder
tank. In air colder than 9 °C the discharge gas reaches its limit of 150 °C first, above the lowest
speed, and the colder the air, the colder the tank at which it does.

Each step uses the limit of its own source state. The set points are lowered once, at construction, to
the charging limit of one reference state (``charge_limit_reference_C``): the rating point's 7 °C
outdoor air for ASHPB, a source at ``Ts`` for GSHPB and WSHPB. An upper set point above 62.93 °C is
therefore lowered for this unit, with a warning, whatever the weather. Where the reduced duty is
withheld at the reference state, the set points are lowered to the cut-out.

While the call for heat stands at the charging limit, the compressor does one of four things:

- *It holds the tank there*, on for a share of each step (``runtime_fraction [-]``). The run counts one
  start for the whole hold. With an upper set point of 62.9 °C the unit of the table does so in air of
  5 °C, because the charge ends at 62.65 °C: without a draw the compressor then runs for 1.2 % of each
  60 s step, and the call for heat stands.
- *It rests and restarts*, if the boiler has a minimum rest time (``min_off_time_s``). Each restart is
  a counted start. A ``"stratified"`` or ``"hybrid"`` tank is held at the limit all the same.
- *It runs on*, if a draw takes more than the smallest duty. The tank cools until the limit leaves the
  duty the draw takes, and settles there.
- *It waits*, if the tank is already warmer than the charging limit, because the source warmed or a
  collector heated it. Once the tank has cooled to the limit, it is held.

.. dropdown:: How the smallest duty and the charging limit are found

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   The charge ends at the hottest tank at which the compressor runs at the duty of the line of *The
   limit as a duty* (:func:`tmhp.compressor_envelope.smallest_duty_on_condensing_limit`). With ``Q_min``
   for the duty there, that is ``T_reach − Q_min / K_tank_hx`` without frost and ``T_reach − (Q_min +
   Q_defrost) / (m K_tank_hx)`` on a frosting coil's line. Either of two limits sets it:

   - The compressor's speed floor. ``Q_min`` is the smallest duty the compressor runs at continuously
     (:func:`tmhp.compressor_envelope.smallest_continuous_duty`; the probe is the lowest rung of the
     duty reduction's ladder, 10 % of the nameplate, so the floor is the one ``analyze_steady`` has:
     the least duty its search finds the speed floor to deliver, ``Q_min [W]`` of the probe's off
     row). The R32 15 kW unit at 35 °C outdoor stops at 62.14 °C, found in three cycle solves. No duty
     runs above that temperature.
   - The discharge limit, where the discharge at the line's duty reaches ``T_dis_max`` before the
     compressor is down to its lowest speed. The temperature is then bracketed and halved to 0.005 K.
     The R32 15 kW unit with the wet coil at 3 °C outdoor stops at 62.32 °C, found in 14 cycle solves:
     the compressor delivers 4.63 kW at 23.7 rev/s and discharges at 150.0 °C. Above that temperature
     the line's duty discharges too hot. At some source temperatures a smaller duty, held by the
     discharge limit, would still run against a slightly warmer tank (0.8 K for that unit without frost,
     ``defrost=False``, at −3.5 °C outdoor); the model does not follow it.

   The search stays where a tank can be: for a refrigerant whose limit lies high enough
   the smallest duty would meet the limit above 100 °C, and the stop is then the boiling point, as
   it is without a condensing limit. The 15 kW ASHPB with R600a, ``T_cond_max = 101.5 °C``,
   set points 97–100 °C and a minimum run time of 5000 s is such a case at 12 °C outdoor: one 2400 s
   step from 90 °C charges on the limit until the boiling point stops the compressor
   (``hp_stop_reason == "boiling_limit"``). Its set points are kept as 91.5–94.5 °C: at the rating
   point's 7 °C outdoor air the pressure-ratio ceiling holds the compressor below the limit's duty
   above the cut-out, so the cap is the cut-out.

   ``Q_min`` depends on the source, so a step uses the limit of its own source, and the
   thermostat's cap is that limit at one stated reference: the rating point's outdoor air for
   ASHPB, without frost, the source at ``Ts`` for GSHPB and WSHPB (``charge_limit_reference_C``;
   :func:`tmhp.compressor_envelope.limit_tank_setpoints_to_charge_limit`).

   Where the reduced duty is withheld at that reference (*Where it applies*), as for the WSHPB with
   ``Ts`` at 5 °C or colder, the cap is the nameplate cut-out, and the unit charges as with ``"stop"``
   on every source, warmer ones included.

   Where a step's own stop lies below the set point the compressor stops there while the call stands,
   and the row says ``hp_stop_reason == "condensing_limit"`` (``"boiling_limit"`` when the stop that
   acted was the boiling point: the row names the stop the step was resolved with, not the nameplate
   cut-out).

.. dropdown:: Holding, resting and settling at the charging limit, measured

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``),
   whose charging limit at 35 °C outdoor is 62.14 °C.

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
   62–65 °C, kept as 62.0–62.9 °C, both minimum times 1800 s, three 1200 s steps from 61.0 °C with
   a draw of 0.6 L/min of 40 °C mixed water: 116 s to the stop at 62.14 °C, 1800 s of rest, a
   second run of 249 s; without minimum times the same case holds the tank at the stop, 739 s of
   run time from one start).

   If the tank loses more at the stop than ``Q_min`` (a draw), the compressor is not held to that
   duty: it runs on, the tank cools, the limit leaves it more, and the tank settles below the stop
   where the limit's duty is the loss (R32, 35 °C outdoor, set points 62–65 °C, three 1200 s steps
   from 61.0 °C with a draw of 6 L/min of 40 °C mixed water: the stop is 62.14 °C with 6.13 kW, and
   the tank settles at 60.1 °C, where the limit leaves 10.5 kW, with the compressor running
   throughout).

   On the limit the compressor never delivers less than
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
   asked for 6,126.15 W, its cycle delivers 6,126.76 W). The row then takes that cycle's rates --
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
   heat the 15 kW R32 unit at 35 °C outdoor (set points 62.5–66 °C, kept as 62.5–62.9 °C, a draw of
   0.6 L/min), cooling from 62.65 °C to its stop of 62.1380 °C, ends the step in which it gets
   there at the stop, and the run has one start, with 60 s, 600 s and 3600 s steps.

   That heat is the closing balance's, not the events', so it depends on the step length as that
   balance does: a long step takes the loss of the cooling at the stop's temperature, a run of
   short ones at the warmer temperatures the tank passes through. The hour of this case delivers
   3617.99, 3617.92 and 3617.92 kJ with 60, 600 and 3600 s steps -- 0.002 % apart -- and ends at
   the stop with all three.

   Where the tank reaches the stop in the last moments of a step, so that by the closing balance it
   is not there yet, the compressor starts in the next step. A step with reduced-duty charging
   withheld holds at its nameplate cut-out with the kernel of ``"stop"``, which in the same
   situation counts a second start.

.. dropdown:: A GSHPB held at a stop that the discharge limit sets

   Here the hold depends on the step. The boiler finds its stop anew in each step, against the ground
   as the step finds it. Where the speed floor sets the stop, ground cooled by the hold moves it up a
   little and the hold goes on. Where the discharge limit sets it, colder ground moves it down. The tank
   is then above the stop of the next step, waits until it has cooled to it and starts again, and each
   such start is counted. Short steps therefore count more starts. A longer step also finds colder
   ground, and so a lower stop.

   That is the case of the 8 kW R32 unit on undisturbed ground at 1 to 8 °C, where its stop lies
   between 61.92 °C (at 1 °C) and 63.04 °C (at 8 °C). From 9 °C up the speed floor sets its stop, as
   it sets that of the default R290 unit on ground at 3 to 20 °C. Three hours of the R32 unit from 54 °C
   without a draw, on ground at 3 °C:

   .. list-table::
      :name: charging-hold-gshpb
      :header-rows: 1
      :widths: 20 40 40

      * - Steps
        - No minimum rest (default)
        - ``min_off_time_s=1800``
      * - 60 s
        - 1.082 kWh of heat, 120 starts
        - 1.070 kWh of heat, 6 starts
      * - 600 s
        - 1.081 kWh of heat, 7 starts
        - 1.070 kWh of heat, 6 starts
      * - 3600 s
        - 1.069 kWh of heat, 2 starts
        - 1.058 kWh of heat, 6 starts

   At such a stop the discharge is on its limit, and the step's own cycle, which runs for a part of the
   step, can discharge slightly above it. The compressor then stops at the hottest tank at which the
   cycle runs, less than 0.05 K below, and the row says ``hp_stop_reason == "discharge_limit"``. Give the
   unit's minimum rest time where the number of starts matters.

Where it applies
================

The charge can follow the condensing limit only where that limit is the one in force. In cold air
another limit holds the compressor below the nameplate duty: for the R290 unit the pressure ratio, from
−13 °C down, and for the R32 unit the discharge temperature, from −3 °C down. Colder still no cycle runs.
With the dry coil the R32 unit meets its limit in warmer air, from −1 °C down.

.. chart:: range-chart
   :data: charge-verdicts
   :name: charge-verdicts-chart
   :alt: Source temperatures from −30 to 20 °C at which six boilers charge on at reduced duty. The default ASHPB does from −12 °C up with R290 and from −2 °C up with R32. With the dry coil it is the same with R290, and R32 charges on from 0 °C up. The WSHPB does from 6 °C source water up, the GSHPB at every ground temperature from 3 °C. In colder air or water another limit withholds it.

   Whether a charge goes on past the cut-out, at each whole degree of the source: the outdoor air of the
   15 kW ASHPB, at the default humidity, the source water of the 8 kW WSHPB, the undisturbed ground of
   the 8 kW GSHPB. In outdoor air from 20 to 45 °C it does with either refrigerant and either coil.

For each source state the model solves three cycles along the way: at the knee, in the middle and at
the charging limit (the *stop*). If one of them does not run, misses its duty by more than 0.1 % or names
a limit other than the condensing one, reduced-duty charging is **withheld**: the step is solved as
``"stop"`` solves it, and ``reduced_duty_withheld`` names the limit. The set points stay where they
are, so the call for heat stands and is not met until the source changes.

.. dropdown:: The check and its values

   The R32 figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   The events take the condensing limit's duty for the whole stretch from the knee to the stop. That is the
   tank's path only where the condensing limit is the limit that governs that stretch. With a cold source
   another one can hold the compressor below it -- the source fluid's freezing limit, the pressure-ratio
   ceiling, the outdoor coil at its largest airflow, a discharge-temperature ceiling, the compressor's own
   speed ceiling -- and a step integrated along the condensing limit would then credit the tank with heat the
   cycle does not deliver.

   So the stretch is qualified before it is used, once per source state
   (:func:`tmhp.compressor_envelope.condensing_stretch`): the step's cycle is solved at the knee,
   at the middle of the stretch and at the stop, each time asked for the duty of the straight line
   there (*The limit as a duty*; with a frosting coil, the line with its one frost correction). The
   stretch qualifies if all three run, deliver that duty to 0.1 %
   (:data:`tmhp.dynamic_context.DUTY_MATCH_RTOL`; where the condensing limit governs, the R32 15 kW
   unit at 10, 15 and 35 °C outdoor delivers 1.000000 of the duty asked at the knee and the middle,
   and 1.000100 at the stop, where its compressor runs at its speed floor) and name no limit but
   the condensing one.

   The source state is the one the smallest duty is found for, and the verdict is kept with it: the
   outdoor air for ASHPB, the source water for WSHPB, the ground as the step finds it for GSHPB
   (every step that gets to the limit). That verdict depends on the machine and its source state
   alone -- not on the step, and not on where in the stretch the tank is. Whether a given step of a
   qualified source state is withheld also depends on the step itself, through the check of its own
   cycles described below.

   With a frosting coil the knee depends on the frost of its own cycle, so the check has to find it
   first. It starts from the coldest tank the knee can be at, up to 1.5 K below it, and asks each cycle
   on the way for the nameplate duty. A hotter tank only tightens the discharge limit and the
   pressure-ratio ceiling. Where one of them holds a cycle on the way below that duty, or leaves it no
   operating point, it does so at the knee too: the stretch does not qualify, and the check ends there.

   A withheld step is the step of ``"stop"`` in every respect: the same cycle solves, heat,
   electricity and labels, with the nameplate cut-out.

   Two keys say what happened: ``reduced_duty_fraction [-]`` is 0, and ``reduced_duty_withheld``
   names what withheld the charging on every row in which the nameplate cut-out then acted (the
   compressor stopped at it, or stayed off above it; ``hp_stop_reason == "condensing_limit"``). The
   name is the ``capacity_binding`` of the first cycle of the check that was held below the
   duty asked (for example ``"source_fluid_freezing"``, ``"pressure_ratio"``, ``"outdoor_coil"``,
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
   outdoor coil (``outdoor_wet_coil=False``) the R290 edges are the same and the R32 ones are others;
   the second table gives them.

   .. list-table:: The 15 kW ASHPB, outdoor air from −30 to 45 °C
      :name: charging-verdicts-ashpb
      :header-rows: 1
      :widths: 40 30 30

      * - verdict
        - R290
        - R32
      * - qualifies
        - −12 to 45 °C
        - −2 to 45 °C
      * - withheld, ``"discharge_temperature"``
        - none
        - −6 to −3 °C
      * - withheld, ``"pressure_ratio"``
        - −16 to −13 °C
        - none
      * - withheld, ``"discharge_temp_above_max"`` (no cycle at the knee)
        - none
        - −19 to −7 °C
      * - withheld, ``"pr_above_max"`` (no cycle at the knee)
        - −30 to −17 °C
        - −30 to −20 °C

   From −2 to 8 °C the discharge limit sets the end of the R32 unit's stretch (60.58 °C at −2 °C, 63.03 °C
   at 8 °C), from 9 °C up the speed floor does. From −6 to −3 °C the discharge limit holds a cycle of the
   check below the nameplate duty, at the knee or on the way to it (11.5 kW at −6 °C, 14.7 kW at
   −3 °C), and colder than that the first cycle on the way does not run. For the R290 unit it is the
   pressure ratio at its ceiling that holds such a cycle in cold air (14.5 kW at −13 °C, 4.9 kW at
   −16 °C).

   Where the first cycle does not run the verdict is its ``failure_reason``. Below the
   cut-out the pressure ratio or the discharge limit then stops the compressor or keeps it off, and the
   tank does not get to the cut-out. The R290 unit at −17 °C, set points 70–72 °C, one hour from 60 °C
   without a draw, stops at 66.52 °C in 60 s steps and in 900 s steps, and its rows carry the
   ``hp_stop_reason`` ``"pressure_ratio_limit"`` and no ``reduced_duty_withheld``. A tank above the
   cut-out of 67.99 °C, where the compressor stays off while the call stands, has
   ``reduced_duty_withheld == "pr_above_max"``.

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
        - −12 to 45 °C
        - 0 to 45 °C
      * - withheld, ``"discharge_temperature"``
        - none
        - −4 to −1 °C
      * - withheld, ``"pressure_ratio"``
        - −16 to −13 °C
        - none
      * - no run (``"discharge_temp_above_max"``)
        - none
        - −18 to −5 °C
      * - no run (``"pr_above_max"``)
        - −30 to −17 °C
        - −30 to −19 °C

   The R32 unit's discharge limit holds the cycle below the nameplate duty from −4 to −1 °C, and no duty
   runs against it from −18 to −5 °C (``"discharge_temp_above_max"``). The frost correction, which
   raises the duty of the running cycle, moves that edge: with ``defrost=False`` the unit qualifies from
   −2 °C up. The pressure-ratio ceiling leaves the R290 unit less than the nameplate duty from −16 to
   −13 °C (``"pressure_ratio"``).

   Colder still, no cycle runs at the envelope stop. A tank just below the stop then has rows with
   ``failure_reason == "pr_above_max"`` and no ``reduced_duty_withheld``; a tank above it, where
   the compressor stays off while the call stands, has ``reduced_duty_withheld == "pr_above_max"``.
   (For the R32 unit at −19 °C it is ``"discharge_temp_above_max"``: the check starts at a tank colder
   than the stop, where that limit refuses the cycle first.) At −6 and −5 °C the R32 unit's first cycle of
   the check still runs, held below the nameplate duty, and for a tank above the stop the key is
   ``"discharge_temperature"``.

   .. list-table:: The 8 kW R290 WSHPB and GSHPB
      :name: charging-verdicts-wshpb-gshpb
      :header-rows: 1
      :widths: 36 24 40

      * - machine (source, range)
        - qualifies
        - withheld
      * - WSHPB (source water, 2 to 30 °C)
        - 6 to 30 °C
        - 2 to 5 °C (``"source_fluid_freezing"``: 6.2 of 8 kW at the knee at
          5 °C, 3.4 kW at 4 °C, no cycle at 3 °C)
      * - GSHPB (undisturbed ground, 3 to 20 °C)
        - 3 to 20 °C
        - none

   The qualification is strict about the knee. A compressor that falls short of the nameplate duty
   there by more than 0.1 % at its speed ceiling withholds the charging (``"compressor"``),
   although only the lower end of the stretch is affected. With the default ceiling of 120 rev/s
   that does not occur for the machines above: the knee cycle runs at 110.5 rev/s at most (R290 at
   −12 °C), and in colder air another limit holds it first. It does occur
   for a compressor given a lower ceiling (``rps_max``): the 15 kW R290 unit with 100 rev/s is
   withheld as ``"compressor"`` from −13 to −8 °C (14.69 kW at the knee at −8 °C), with 105 rev/s
   from −13 to −10 °C (14.8 kW at −10 °C); in colder air the pressure ratio holds both. The reason for the
   strictness is the step size. Below the tank temperature at which the ceiling's duty meets the condensing
   limit a step has one duty for its whole full-duty stretch, the one its cycle delivers at that stretch's
   mean, while the ceiling's duty falls as the tank warms. A knee accepted there would make the
   time on the limit and the electricity of a charge depend on the length of the steps.

.. dropdown:: What the option adds, and five withheld cases against the plain stop

   What qualifying adds, against a ``"stop"`` model built with the same set points (which it caps
   at the cut-out), one hour from 50 °C without a draw in 60 s steps, set points 60–62 °C for R32
   and 70–72 °C for R290: with outdoor air, source water or undisturbed ground at 10 °C the charge
   goes on to the upper set point, and the hour ends 4.0 K warmer and delivers 0.71 kWh more (15 kW
   units) or 0.47 kWh more (8 kW units). Where the stretch ends below the upper set point, as in
   warm air, it adds less: the R32 unit at 40 °C outdoor stops at the end of the stretch, 60.78 °C,
   and ends the hour 3.0 K warmer with 0.53 kWh more. Where it is withheld the run differs from
   that ``"stop"`` model only by the band it keeps. Where the compressor gets to the cut-out the
   call stands, and the compressor holds the tank there instead of letting it cool: 0.01 to
   0.04 kWh more. Where it does not (``"pr_above_max"``, ``"discharge_temp_above_max"`` at −5 °C and
   colder, and source water at 3 °C and colder), the two runs differ by less than 0.0001 kWh in
   heat and in electricity.

   Measured without a draw of hot water (``dhw_usage_schedule`` zero throughout). The ASHPB cases
   are the 15 kW R32 and R290 boilers with the default wet outdoor coil, one hour from 57.5 °C; the WSHPB
   case is the default 8 kW R290 boiler. Each of these source states gives the rows of a ``"stop"``
   model with the same band, in every column of those rows and with no tolerance; the band is set
   on that model after it is built, because ``"stop"`` caps set points above the cut-out at
   construction (``tests/test_reduced_duty_charge.py``,
   ``tests/test_docs_limits_operating_page.py``):

   - outdoor −5 °C, R290, with an outdoor coil of a fifth of the default conductance
     (``LMTD_ou_rated=32.5``), set points 70–72 °C. At the knee (66.14 °C) that coil, at the fan's
     largest airflow, lets the cycle deliver 13.2 of the 15 kW the condensing limit would leave, so
     ``reduced_duty_withheld == "outdoor_coil"``. The compressor runs to the nameplate cut-out and holds
     the tank there, 475 to 485 s of run time in the hour: 67.99 °C, 1.89 kWh of heat and 1.5 kWh of
     electricity, the same to the last digit shown with 60 s, 600 s and 3600 s steps;
   - outdoor −15 °C, R290, set points 70–72 °C: on the way to the knee, at 66.50 °C, the
     pressure ratio is at its ceiling ``PR_cycle_max`` of 11 and the cycle
     delivers 8.3 kW (``"pressure_ratio"``); 67.99 °C, 1.89 kWh and 1.3 kWh at
     the three step sizes;
   - outdoor −3 °C, R32, set points 60–62 °C: on the way to the knee, at 56.53 °C, the discharge
     limit ``T_dis_max = 150 °C``, at the set superheat, holds the cycle at 14.7 kW
     (``"discharge_temperature"``); 57.99 °C, 0.1298 kWh and 0.064 kWh at the three step sizes;
   - outdoor −8 °C, R290, with a compressor ceiling of 100 rev/s
     (``rps_max=100``), set points 70–72 °C: at its ceiling the compressor
     delivers 14.7 kW at the knee (``"compressor"``); 67.99 °C, 1.89 kWh and
     1.2 kWh at the three step sizes;
   - the 8 kW R290 WSHPB with source water at 4 °C and
     ``T_dis_max = None``, set points 75–76 °C (kept as 71.8–72.8 °C, the charging limit at the
     reference source), ten minutes from 68.1 °C: the source water's freezing
     limit leaves 3.4 of 8 kW at the knee (``"source_fluid_freezing"``), and the
     compressor stays off above the cut-out of 68.0 °C in 60 s steps and in one
     step alike. With source water at 3.1 °C no cycle runs at the knee, and the
     key carries the cycle's ``failure_reason``, also
     ``"source_fluid_freezing"``.

.. dropdown:: A limit between the three cycles: the charge then depends on the step

   The check samples three points. A limit that acts only strictly between two of them is not seen;
   the rule assumes that a limit which leaves the knee, the middle and the stop alone leaves the
   stretch between them alone. A check of each step stands behind that assumption, so that no row
   is credited with heat its cycles did not deliver and no step under another limit is recorded as
   reduced-duty charging: the two cycles of a step on the limit -- one at the mean of its full-duty
   stretch and one at the mean of its stretch on the limit -- are read as the three qualification cycles
   are. Each has to deliver the duty the events took there (the nameplate duty, the limit's duty) to
   the same 0.1 %, and to name no limit but the condensing one in ``capacity_binding``.

   A third cycle is solved at the hottest tank of the stretch on the limit, and asked about the discharge
   limit and the pressure ratio only. Where one of these two keeps it or the cycle at the mean of the
   stretch from its duty, the charge ends at the hottest tank at which the cycle still delivers: that tank
   is found with further cycles, to 1/64 K, and the row names the limit in ``hp_stop_reason``. Any other
   reason at the hottest tank ends nothing: the charge ends at the stop of the condensing limit, where
   the smallest duty can already be refused for that limit itself.

   A step for which there is no such tank, or whose cycle at a mean fails for another reason, is withheld
   the same way as by the check, with ``reduced_duty_withheld == "cycle"`` where the stretch itself had
   qualified.

   That goes for a full-duty cycle that fails outright too: whether the compressor runs in that
   step, and with which cycle, is then what ``"stop"`` resolves, with the same search for the tank at
   which the compressor stops.

   Of the charges of the default machines measured here only that of the R32 GSHPB on ground at 3 °C needed it
   (*Where the charge ends*). In the others the cycles delivered 1.000000 of the duty asked where the
   compressor runs above its speed floor, and 1.000100 where it runs at the floor: at the stop, and on the
   first run of the case with a minimum rest, whose mean water temperature, 61.61 °C, lies below the stop.

   That second check is made at the means of the step's own stretches, and those move with the step
   length and with the tank temperature the step starts from. So where the assumption fails -- a
   limit that acts only between the three sampled tank temperatures -- the charge **depends on the
   step size**: it ends where that limit begins if a step's cycle lands where the limit acts, and goes
   on past it if the cycle lands elsewhere.

   A constructed case (default R290 WSHPB with ``T_dis_max = 97 °C`` and a compressor whose
   efficiency dips around 35 rev/s: ``eta_ov = (0.8 - 0.4 exp(-((rps - 35) / 3) ** 2)) (1 -
   f_loss)`` with the map's ``f_loss`` (``tests/test_reduced_duty_charge.py``); set points 72–73
   °C; source water 16 °C, no draw, one hour from 68.95 °C): at the knee
   (67.99 °C, 50.3 rev/s), the middle (70.56 °C, 31.3 rev/s) and the stop (73.12 °C, 15.0 rev/s)
   the cycle delivers the condensing limit's 8,000, 5,070 and 2,141 W, and the stretch qualifies.

   Between the knee and the middle, from 69.39 to 70.43 °C, the discharge limit holds the cycle below
   that duty (``capacity_binding == "discharge_temperature"``).
   With 60 s steps the first step's stretch on the limit has its mean at 69.41 °C, is asked for
   6,377 W and delivers 5,341 W. The hottest tank at which the cycle still delivers what the
   condensing limit leaves is 69.38 °C: the charge ends there, and the compressor holds the tank
   there for the rest of the hour (``hp_stop_reason == "discharge_limit"``).
   Steps of 600 s and 3600 s have their means elsewhere and charge on to the upper set point:

   .. list-table::
      :header-rows: 1
      :widths: 16 20 20 22 22

      * - steps
        - tank after the hour
        - heat
        - electricity
        - rows stopped by the discharge limit
      * - 60 s
        - 69.38 °C
        - 0.0905 kWh
        - 0.0358 kWh
        - 60 of 60
      * - 600 s
        - 72.67 °C
        - 0.4783 kWh
        - 0.2026 kWh
        - 0 of 6
      * - 3600 s
        - 72.67 °C
        - 0.4783 kWh
        - 0.2026 kWh
        - 0 of 1

   The 60 s run ends the hour 3.29 K cooler and delivers 19 % of the heat and 18 % of the
   electricity of the longer ones. For the default WSHPB, on whose
   charge the condensing limit governs throughout, runs of 60 s and 3600 s steps differ by 0.02 K, 0.01 % of
   the heat and 0.4 % of the electricity (one hour from 50 °C, set points 70–72 °C).

   Every row is still consistent in itself -- none is credited with heat its cycle did not deliver --
   but the run as a whole is not the same run at two step sizes, and none of them follows the unit
   along the limit that actually holds it there. The rows do not identify the situation. The 60 s rows
   say where the discharge limit ended the charge, not that a warmer tank could be charged again, and
   the 600 s and 3600 s rows say nothing at all, because their cycles did not land on the limit: a run
   without such a stop is not shown to be free of one (``tests/test_reduced_duty_charge.py`` pins this
   case). More sampling points would move the gap, not close it, because the model does not follow
   another limit inside the step (*What it does not cover*).

   ``reduced_duty_withheld == "cycle"`` says only that a cycle did not run as required and gave no name
   of its own. It is written for a step of a qualified stretch whose own cycle -- on the limit, or at the
   full duty below the knee -- misses the duty the events took by more than 0.1 % either way, or is held
   by a limit for which no stop is looked for, and where the stretch itself did not qualify because one of
   its three cycles did not run without a ``failure_reason``, or carries ``"cycle"`` as its
   ``capacity_binding``. So the value proves neither that the stretch qualified nor that a limit lies
   between the sampled points.

The row
=======

.. list-table::
   :class: stack-narrow stack-term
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

``"reduce_duty"``, the default, is the high-pressure limiting of an inverter unit, whose controller
lowers the compressor's frequency while the condensing pressure stands at its limit. The model takes
that as a continuous duty, and starts at the limit itself. ``"stop"`` is a fixed-speed unit that its
high-pressure switch stops, or a hot-water controller whose highest heat-pump tank temperature is the
cut-out. With the default, keep in mind:

- **A cold spell can break the charge.** The default 15 kW R290 unit with set points of 70 and 72 °C,
  one hour from 60 °C, takes the tank to 72.00 °C at −12 °C outdoor. At −13 °C it stops at 67.99 °C,
  because the pressure ratio then holds the compressor.
- **With R32 a cold spell takes the tank below the lower set point.** The set points stay at 60 and
  63 °C, but from −4 to −3 °C outdoor the charge ends at 57.99 °C, and in colder air the discharge limit
  stops it at a colder tank: at 57.86 °C at −5 °C and at 53.08 °C at −10 °C, in 60 s steps from 50 °C. At
  −14 °C the unit does not start.
- **The end is not a catalogue figure.** It has not been compared with the highest leaving water
  temperatures that manufacturers publish by outdoor temperature.
- **Neither option has a booster heater.** Real units heat a tank above the heat pump's reach with an
  electric one. Here the set point is lowered with a warning, and the results leave that heat out.
- **A run takes several times as long to compute** if its steps reach the limit, most of all where the
  source temperature changes from step to step (*Electricity*).
- **A tank that a collector also heats needs steps of 15 minutes or less** when the upper set point
  lies above the cut-out. In longer steps the hours of the heat pump's starts move, and with them the
  heat the collector can still store.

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
therefore integrates the charge exactly between its events, the knee and the charging limit among
them, and an hour in steps of 60 s, 600 s or 3600 s gives the same charge. There are two exceptions. A
tank that loses a large part of the compressor's heat needs short steps with either option. The number
of starts of a GSHPB held at a stop that the discharge limit sets depends on the step (*Where the charge
ends*).

.. dropdown:: The error against a fine-step integral

   The figures of this fold are for the dry outdoor coil (``outdoor_wet_coil=False``).

   The in-step thermostat (:func:`tmhp.dynamic_context.simulate_thermostat_step`, ``duty_limit``)
   already integrates a linear tank equation exactly between its events. The stretch on the limit
   is one more linear equation, so it is integrated exactly too, with the knee as an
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
        - 0.006 K, 0.003 %
      * - 4.6 W/K (38 h)
        - 0.010 K, 0.01 %
        - 0.023 K, 0.02 %
      * - 76.65 W/K (2.3 h)
        - 0.12 K, 0.3 %
        - 0.22 K, 1.8 %

   On the limit the duty itself follows the tank temperature, so a difference in the temperature a
   step ends at carries into the next step's heat; a tank that loses a large part of the
   compressor's heat (the last row: 3 of 15 kW) needs short steps with either option.

Electricity
===========

A step that spends time on the limit solves one more cycle, at the mean tank temperature of that
stretch and the duty the limit leaves there, and takes its power for the whole stretch. In the four
charges from 50 °C measured below, 3600 s steps give 0.2 to 0.5 % less electricity than 60 s steps.
The difference is larger with the dry coil in hot and in cold air: 1.2 % for the R32 unit at 35 °C
outdoor and 1.8 % at 4 °C, with set points of 60 and 62.9 °C.

.. dropdown:: Where that difference comes from, and what the solves cost

   The figures of the R32 unit are for the dry outdoor coil (``outdoor_wet_coil=False``) unless they name a
   frosting one.

   Along the stretch on the limit the condensing pressure is the limit's; only the duty changes,
   from ``hp_capacity`` down to ``Q_min``. A step that spends time there solves one more cycle, at
   the stretch's mean tank temperature and the limit's duty at it -- which is the stretch's mean
   duty exactly, the limit being linear in the tank temperature. That is the midpoint rule in the
   one variable that varies, as the full-duty stretch is the midpoint rule in the tank temperature.

   Its error is the curvature of the power over the duty (the power is close to linear in it:
   0.26–0.31 W per W from 15 to 5 kW for the R32 unit at 15 °C outdoor) times the spread of the duty inside
   one step. Measured on a whole charge from 50 °C, 3600 s against 60 s steps: −0.21 % (ASHPB R32 at 15
   °C outdoor), −0.54 % (ASHPB R290 with a frosting coil at 0 °C), −0.52 % (GSHPB R290), −0.38 %
   (WSHPB R290).

   A step that does not reach the cut-out is solved exactly as with ``"stop"``. One that does costs
   one cycle per stretch and, where the tank warms on the limit, one more at the hottest tank it gets
   to, which says whether the charge gets there. The first such step of a source state also pays for the stretch: the cycle at the knee, then the
   search for the stop (three solves where the speed floor sets it, 14 where the discharge limit does in
   the case under *Where the charge ends*), then the cycles at the middle and at the stop. ASHPB and
   WSHPB keep the result per source state; GSHPB, whose source is the ground as the step finds it, pays
   it in every step that gets to the limit. A stretch that fails at the knee costs that one cycle and no search.

   In frosting air the check also has to find the knee: two or three solves more where the stretch
   qualifies, and 2 to 11 in all where the discharge limit or the pressure ratio withholds it. The knee
   is looked for only where the compressor runs, or is called, with the tank at or above the coldest
   knee that air allows; with a lower set point above the knee every call needs it.

   Cycle solves and CPU time of the 15 kW ASHPB with its default wet coil, on one thread of a Linux
   server (the counts are exact, the times those of three runs, which agree to 4 %):

   .. list-table::
      :name: charging-cost
      :header-rows: 1
      :widths: 48 26 26

      * - Run
        - ``"stop"``
        - ``"reduce_duty"``
      * - One day of 60 s steps, R290, set points 60–65 °C
        - 27 solves, 0.3 s
        - 27 solves, 0.3 s
      * - The same day, R32, default set points
        - 65 solves, 0.5 s
        - 18,767 solves, 80 s
      * - 14 such days 8 K colder, 1 h steps, R290, set points 70–72 °C
        - 498 solves, 1.7 s
        - 1,729 solves, 6.4 s
      * - The same days, R32, set points 60–62 °C
        - 5,179 solves, 22 s
        - 7,185 solves, 29 s

   The day is the one of :doc:`Simulate a day of hot water use </tutorials/realistic-dynamic-simulation>`.
   Its set points with R32 lie above the knee, and its outdoor temperature changes every minute, so
   nearly every step solves a stretch of its own. An outdoor temperature held over several steps needs
   one stretch for all of them. The 14 days repeat the hourly means of its weather and its draws in
   outdoor air 8 K colder (−11 to 5 °C), from 60 °C.

   With either option a charge that the discharge limit or the pressure ratio ends costs the search for
   its stop. The R32 unit asks for a duty at about ten tank temperatures in each such hour of the 14
   days, where the outdoor temperature changes from step to step.

   A wet suction (``x_suction_min`` below 1, :ref:`suction-cooling-option`; off by default) makes the
   solves slower wherever the discharge limit binds, because each candidate above the limit is then
   solved again for its suction state. With ``x_suction_min=0.9`` the R32 unit takes 0.1 to 0.2 s per
   solve at −8 and −2 °C outdoor, against less than 0.01 s in the day above, and so 1 to 2 s for a step
   on the limit.

What it does not cover
======================

Where another limit than the condensing one governs somewhere between the knee and the charging
limit, the charge ends at the cut-out or below it, although ``analyze_steady`` and a real inverter unit
would go on at the duty that other limit leaves. That duty is not followed inside a step: it is not a
straight line in the tank temperature, and it can end abruptly. Where the discharge limit sets the charging
limit, the smaller duties it would still leave above that temperature are not followed either.

With a frosting outdoor coil the limit binds the frost-free cycle, and the frost state is that of the
nameplate duty, as on every step. ``analyze_steady`` itself is not changed by the option.
