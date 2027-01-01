.. index:: ! thermostat, ! set point, ! time step

.. _time-step-and-thermostat:

========================
Time step and thermostat
========================

A 15 kW machine on the default 151 L tank fills the 5 K thermostat band
in about 3.5 minutes. With any longer step the tank reaches a bound
part-way through a step. The three boilers' ``analyze_dynamic`` and ``step()``
therefore follow the thermostat inside each step, and a row reports what
the step added up to.

Inside one step
===============

.. chart:: run-chart
   :data: one-step
   :name: thermostat-one-step
   :alt: The tank cools from 60.8 to 60 °C, the compressor lifts it to 65 °C in 5.4 minutes and stops, and the tank cools again. The row of a 15-minute step reports the same end temperature and the same average heat.

   A quarter hour of the default boiler at 5 °C outdoors with a draw of 3 L/min,
   solved in steps of 5 seconds. One step of 15 minutes ends at the same tank
   temperature, and its row holds the average of the heat.

- The tank heat balance over the step is linearised in the tank
  temperature (draw-off, envelope loss and subsystem heat), and the
  switching events are found on its exact solution: the compressor
  stops when the tank reaches the upper bound and starts when it falls to
  the lower bound, possibly several times in one long step.
- The cycle is quasi-steady: it is solved at the mean tank temperature of
  the compressor's run in that step, and the step reports the run-time
  fraction with the averaged heat and power.
- A run ends where an operating limit ends it. Whether the pressure-ratio
  and the discharge-temperature limit leave a duty is known only from a
  cycle. Where the cycle no longer runs at the hottest tank of the run, the
  hottest tank it does run for is found with further cycles, and the
  compressor stops there inside the step.
- The tank update itself stays the implicit balance over the step, fed
  with that average heat, so the first-law balance closes for every
  ``dt_s``.

How long a step may be
======================

Results converge as ``dt_s`` shrinks instead of drifting with
it. For the default ASHPB, a 24 h run with hot-water draws gives the same
daily heat input and electricity within about 2 % from 60 s to 900 s
steps, and never exceeds the upper bound.

What a long step still loses is the resolution of its inputs: a 30-minute draw
averaged over an hourly step is a gentler draw, so the tank dips less
and hourly results differ from minute results by the inputs, not by the
controller, as long as no operating limit acts. A 1-minute step resolves
typical hot-water draws; 10–15 min steps (common co-simulation exchange
intervals) are fine for daily or annual energy.

A charge that the pressure ratio or the discharge temperature ends stops at the
same tank temperature with any step, as long as the source of the heat does not
depend on the run. One that runs on along the condensing limit does so where
that limit governs it throughout; :doc:`condensing-limit-charging` has a case
where another limit acts on a part of the way, and there the end depends on the
step. The step still has one duty and one power, those of the cycle at its mean, while
near a limit both change as the tank warms. That leaves a difference in the
electricity:

.. list-table:: One hour of the 15 kW ASHPB from a cold tank, set points 60–62 °C, no draw
   :name: step-length-at-a-limit
   :header-rows: 1
   :widths: 34 22 22 22

   * - Charge
     - Warmest tank
     - Heat
     - Electricity, 3600 / 900 / 300 / 60 s
   * - R290 at −25 °C from 40 °C, ended by the pressure ratio
     - 51.72 °C
     - 2.09 kWh
     - 1.29 / 1.40 / 1.35 / 1.35 kWh
   * - R32 at −5 °C from 45 °C, ended by the discharge temperature
     - 53.53 °C
     - 1.53 kWh
     - 0.745 / 0.746 / 0.747 / 0.743 kWh

   The warmest tank is the same to 0.01 K with the four steps, and the heat to 0.1 %.

The stop of a GSHPB depends on the ground, which the run itself cools. A long
step sees one state of the ground, so there the warmest tank differs a little
with the step: 55.8 °C with steps of an hour and 55.6 °C with steps of a minute
for the 8 kW R32 unit on ground at −3 °C.

The PV and battery variants compare the array with the power of the running
heat pump, for the run-time fraction of the step, and not with the step's
average power. Their direct use and grid import therefore change little with
the step. The time of the run inside the step is not used: it is placed in the
middle, and several runs in one step count as one. This matters only where the
battery is full or empty in that step (see :doc:`/models/solar-and-battery`):
an hourly step that holds several runs can then discard more array power than
short steps do.

The bounds of the band
======================

An ASHPB asks for 60 and 65 °C as its lower and upper bounds, a GSHPB and a WSHPB
for 55 and 65 °C. The condensing limit of a refrigerant can lower them: with R32
the bounds are 60 and 63 °C on the ASHPB, 55 and 63 °C on the other two. Read
``T_tank_w_lower_bound`` and ``T_tank_w_upper_bound`` on the boiler for the
effective values.

The constructors refuse set points outside 0–100 °C, and the heat pump
never heats the tank past 100 °C even when a minimum run time
holds it past the upper bound; the solar collector loops stop at their own
storage limit (``T_stc_tank_max``, 85 °C). If heat from another source takes
the tank above 100 °C anyway, a ``RuntimeWarning`` says so: the lumped
tank has no boiling or relief valve.

``hp_on_schedule`` limits when the heat pump may run, as windows
``[(start_h, end_h), ...]`` of the hour of day (``start_h <= hour <
end_h``). ``None`` (the default) is always; an empty list has no window,
so the heat pump never runs, as ``[(0, 0)]``. The hour is that of the step's
start, so a window that contains no step start never runs the heat pump.

Minimum run and rest times
==========================

By default the compressor can start and stop at any moment. Real
compressors are held to a minimum run and rest time (typically 3–5
minutes); set ``min_on_time_s`` / ``min_off_time_s`` on the boiler to
apply them. A minimum run holds the compressor past the upper bound, so
the tank overshoots it by up to ``hp_capacity * min_on_time_s / C_tank``.

The envelope stop
=================

The three boilers also have an *envelope stop*: the tank temperature at which the nameplate duty would
condense above ``T_cond_max``, that is the saturation temperature at the condensing-limit pressure (the
bubble point for a blend) less the tank heat-exchanger approach ``hp_capacity / K_tank_hx``. The approach
is 7.01 K, so the stop is 67.99 °C for the default R290 boilers (``T_cond_max`` 75 °C) and 57.99 °C for
an R32 ASHPB (65 °C).

With ``condensing_limit_control="stop"`` (a fixed-speed unit) a charge ends there. So it does in the
``"stratified"`` and ``"hybrid"`` tanks of the GSHPB. By default the mixed tank charges on past it at a
reduced duty (next section), and its charge ends at a hotter tank. An upper set point above the end of
the charge is capped there (see :ref:`GSHPB default sizing <gshpb-defaults>`); the default 65 °C of the
R290 GSHPB and WSHPB lies below it with either option.

In the cold the pressure ratio or the discharge temperature can reach its limit at a colder tank than
that, with either option. The compressor then stops at the hottest tank for which a cycle still runs: at
53.53 °C for the R32 ASHPB at −5 °C outdoor, and at 51.72 °C for the R290 one at −25 °C.

The end of the charge matters when a minimum run time would carry the run past it: this protection stop
outranks the minimum run time. Without a stop, a minimum run would carry the tank past it by an amount
that depends on the step.

.. dropdown:: A minimum run time of 30 minutes, with three step lengths

   With ``min_on_time_s=1800``, a 2 h run from 50 °C with no draw (7 °C outdoor air for the ASHPB,
   ground and source water at the default 16 °C) stops the compressor once, in a ``condensing_limit``
   stop and not in a ``condensing_temp_above_max`` step, with 60, 300 and 600 s steps alike: the default
   R290 GSHPB and WSHPB within 0.1 K of 73.0 °C, an R32 ASHPB within 0.1 K of 63.2 °C. With ``"stop"``
   they stop at 67.99 °C and 57.99 °C, the tank peaking within 0.03 K below the stop.

The envelope stop also acts in a ``"stratified"`` or ``"hybrid"`` tank whose coil water is hotter than
the tank mean the thermostat reads (a coil in the top node): there the stop is the run time at the
nameplate duty after which the water around the coil gets to the envelope stop, found on trial steps of
the node model. While the thermostat still calls at the stop, the compressor holds the water at it (it
runs the share of the step that delivers the heat the water loses, one start), instead of failing step
after step; a mixed tank called at the end of its charge is held there against its losses the same way.
Such a step is a normal stop: ``failure_reason`` stays ``"none"`` and ``hp_stop_reason`` names the limit,
``"condensing_limit"``, ``"discharge_limit"`` or ``"pressure_ratio_limit"``. A called step that is too hot
for any cycle from its start to its end is off, with the ``failure_reason``.

Charging past the stop at a reduced duty
========================================

An inverter unit does not stop at the envelope stop: it slows its compressor
and keeps charging at the duty the limit leaves. That is the default,
``condensing_limit_control="reduce_duty"``. The run goes on past the envelope
stop, the tank approaching the limit as a first-order lag that is solved
inside the step, and ends where the limit leaves less than the smallest duty
the compressor runs at (or at 100 °C, ``hp_stop_reason == "boiling_limit"``,
if that comes first).

This applies in the source states in which the condensing limit governs that
whole stretch. In the others (a cold source that brings in the pressure-ratio
ceiling, the freezing limit, a discharge-temperature limit or a low speed
ceiling) the charge ends at the envelope stop, or below it where no cycle runs
that far, and ``reduced_duty_withheld`` says why a charge that got to the
envelope stop did not go on. Its value is ``"cycle"`` where a cycle did not run as required and
gave no name. One of the causes of that is a limit that the check of the source
state did not see, and with such a limit the charge depends on the step size.
:ref:`Charging at the condensing limit <reduced-duty-charging>` shows the charge
and lists the causes.
