.. _reduced-duty-charging:

================================
Charging at the condensing limit
================================

ASHPB, WSHPB and GSHPB with a lumped tank charge the tank on past the
nameplate cut-out at a reduced duty in a dynamic run, as an inverter unit does
(``condensing_limit_control="reduce_duty"``, their default). With ``"stop"``
the charge ends at the cut-out; the stratified and hybrid tanks of GSHPB always
stop there. :doc:`/results/operating-limits` gives the condensing limit, the
cut-out and the cap on the thermostat band; this page gives the method, its
error and where it applies, with the cases measured. The air-source figures
below are those of the dry outdoor coil (``outdoor_wet_coil=False``) unless the
default wet one is named (:ref:`ashpb-wet-outdoor-coil`).

The limit as a duty
===================

The cycle condenses at the tank temperature plus ``Q / K_tank_hx``, so on the limit a cycle without frost on the outdoor coil
delivers ``Q_lim(T) = K_tank_hx (T_reach − T)``, with ``T_reach`` the bubble
point of the limit pressure
(:func:`tmhp.compressor_envelope.condensing_tank_reach`). The nameplate
cut-out is where ``Q_lim`` equals ``hp_capacity``. With a frosting outdoor
coil a dynamic run takes the heat on the limit as the mean over frosting and
defrost, with one frost correction ``m`` and one defrost heat ``Q_defrost``
held over the whole stretch: again a straight line in the tank temperature,
``m K_tank_hx (T_reach − T) − Q_defrost``. The tank temperature at which the
line leaves ``hp_capacity``, the *knee*, is the nameplate cut-out without frost
and lies below it with frost (56.42 °C against 57.99 °C for the 15 kW R32 unit
with the wet coil at 3 °C outdoor). With the default frost correction
(``DefrostModel(coil_temperature="evaporating")``) that line can lie below
what ``analyze_steady`` delivers (R290 15 kW, −3 °C outdoor, the middle of the
stretch at 70.10 °C: 8,586 W on the line, where ``analyze_steady`` asked for
15 kW delivers 8,732 W and asked for 8,700 W delivers all of it). Without
frost, above the knee the tank follows
``C_tank dT/dt = K_tank_hx (T_reach − T) + P(T)`` (``P``: draw,
loss, subsystems): a first-order approach to ``T_reach`` with the time
constant ``C_tank / K_tank_hx``, 295 s for the default 151 L tank of a 15 kW
unit. An explicit step that applies one cycle's heat over an hour cannot
follow that, so the stretch is integrated inside the step.

Inside the step
===============

The in-step thermostat
(:func:`tmhp.dynamic_context.simulate_thermostat_step`, ``duty_limit``)
already integrates a linear tank equation exactly between its events. The
stretch on the limit is one more linear equation, so it is integrated exactly
too, with the knee as an event. Within that event model -- the
free heat ``P(T)`` a straight line in the tank temperature, the condensing
limit the one that governs the stretch (checked per source state at three
tank temperatures; *Where it applies* below has the check and the case it
does not see) -- the run time and the heat of a step are exact
whatever the step: on an hour's charge of the R32 15 kW unit (15 °C outdoor,
from 50 °C, set points 60–62 °C, no draw), 60 s, 600 s and 3600 s steps give
the same run time to the second and the same heat to 0.01 %. One stretch is
deliberately not the events': the hold of a step in which the tank first
cooled to the stop takes its heat from the balance that closes the step, and
so depends on the step length (*Where the charge ends*; 0.002 % of the heat
of an hour in the case measured there).

That is a statement about the events, not about every tank. The tank
temperature a step ends at does not come from them: as on every step of either
option it is one implicit solve of the tank balance with the step's mean heat
and the loss at the end-of-step temperature. The two agree as far as the loss
changes little over a step, which is the kernel's property and the same with
``"stop"``. Against a fine-step integral that uses nothing of the event model
(R32 15 kW, 15 °C outdoor, 20 minutes from 50 °C, steps of 60, 600 and
1200 s; ``tests/test_reduced_duty_charge.py``):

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
     - 0.023 K, 0.02 %
   * - 76.65 W/K (2.3 h)
     - 0.12 K, 0.3 %
     - 0.22 K, 1.8 %

On the limit the duty itself follows the tank temperature, so a difference in
the temperature a step ends at carries into the next step's heat; a tank that
loses a large part of the compressor's heat (the last row: 3 of 15 kW) needs
short steps with either option.

Where the charge ends
=====================

The charge ends at the *charging limit*, the hottest tank at which the
compressor runs at the duty of the line of *The limit as a duty*
(:func:`tmhp.compressor_envelope.smallest_duty_on_condensing_limit`). With
``Q_min`` for the duty there, it is ``T_reach − Q_min / K_tank_hx`` without
frost and ``T_reach − (Q_min + Q_defrost) / (m K_tank_hx)`` on a frosting
coil's line. Either of two limits sets it:

- The compressor's speed floor. ``Q_min`` is the smallest duty the compressor
  runs at continuously
  (:func:`tmhp.compressor_envelope.smallest_continuous_duty`; the probe is the
  lowest rung of the duty reduction's ladder, 10 % of the nameplate, so the
  floor is the one ``analyze_steady`` has: the least duty its search finds the
  speed floor to deliver, ``Q_min [W]`` of the probe's off row). The R32 15 kW
  unit at 35 °C outdoor stops at 62.27 °C, found in three cycle solves. No duty
  runs above that temperature.
- The discharge limit, where the discharge at the line's duty reaches
  ``T_dis_max`` before the compressor is down to its lowest speed. The
  temperature is then bracketed and halved to 0.005 K. The R32 15 kW unit with
  the wet coil at 3 °C outdoor stops at 62.66 °C, found in 14 cycle solves: the
  compressor delivers 4.06 kW at 20.6 rev/s and discharges at 150.0 °C. Above
  that temperature the line's duty discharges too hot. At some source
  temperatures a smaller duty, held by the discharge limit, would still run
  against a slightly warmer tank (0.2 K for that unit at 1.5 °C outdoor); the
  model does not follow it.

The search stays where a tank can be: for a refrigerant whose limit lies high
enough the smallest duty would meet the limit above 100 °C, and the stop is
then the boiling point, as it is without a condensing limit. The 15 kW ASHPB
with R600a, ``T_cond_max = 101.5 °C``, set points 97–100 °C and a minimum run
time of 5000 s is such a case at 12 °C outdoor: one 2400 s step from 90 °C
charges on the limit until the boiling point stops the compressor
(``hp_stop_reason == "boiling_limit"``). Its set points are kept as
91.5–94.5 °C: at the rating point's 7 °C outdoor air the pressure-ratio ceiling
holds the compressor below the limit's duty above the nameplate cut-out, so the
cap is that cut-out.

``Q_min`` depends on the source --
denser suction gas from a warmer source gives more duty at the lowest speed --
so a step uses the limit of its own source, and the thermostat's cap is that
limit at one stated reference: the rating point's outdoor air for ASHPB,
without frost, the source at ``Ts`` for GSHPB and WSHPB (``charge_limit_reference_C``;
:func:`tmhp.compressor_envelope.limit_tank_setpoints_to_charge_limit`). Where
the reduced duty is withheld at that reference (*Where it applies*), as for the
WSHPB with ``Ts`` at 5 °C or colder, the cap is the nameplate cut-out, and the
unit charges as with ``"stop"`` on every source, warmer ones included. Where
a step's own stop lies below the set point the compressor stops there while
the call stands, and the row says ``hp_stop_reason == "condensing_limit"``
(``"boiling_limit"`` when the stop that acted was the boiling point: the row
names the stop the step was resolved with, not the nameplate cut-out). What
follows depends on the minimum rest time. Without one (``min_off_time_s = 0``,
the default) the compressor holds the tank at the stop, the tank thermostat
switching it at ``Q_min`` against the tank's losses. That hold is the limit of
the thermostat's switching with no differential and no rest (the compressor
runs at the duty it has there, never below ``Q_min``), reported as one run: ``hp_starts [-]`` counts the
start of the hold only, ``runtime_fraction [-]`` is the share of the time the
compressor is on, and the carried state says "running" with a phase age that
counts from that start -- the timers describe the hold, not a compressor that
has run all that time. With a minimum rest time that switching is not
something the compressor can do, and the step resolves it as it happens: stop at the
stop, rest for ``min_off_time_s`` while the tank cools, restart (a counted
start), run back along the limit. Run time, starts and timers then describe
the same compressor (R32, 35 °C outdoor, set points 62–65 °C, kept as
62.0–63.3 °C, both minimum times 1800 s, three 1200 s steps from 61.0 °C with
a draw of 0.6 L/min of 40 °C mixed water: 133 s to the stop at 62.27 °C,
1800 s of rest, a second run of 259 s; without minimum times the same case
holds the tank at the stop, 782 s of run time from one start). A compressor on the limit near the stop runs at its lowest
speed, and the cycle there can have a little more than the duty it is asked
for (100 parts in a million for that unit at the stop: asked for 5,848.85 W,
its cycle delivers 5,849.43 W). The row then takes
that cycle's rates -- heat, power, flows -- at the duty asked, with the
cycle's COP and states, so that the tank gets what the events integrated and
no more: a hold stays at the stop, and the run times are those of the
events. What bounds the excess is the 0.1 % within which a cycle counts as
delivering the duty asked (:data:`tmhp.dynamic_context.DUTY_MATCH_RTOL`), so
the rates are lowered by at most 0.0999 %, and a cycle further off withholds
the step (*Where it applies*). Heat, power and refrigerant flow are scaled
together: heat over power is still the COP of the row, and the heat is the
flow times the enthalpy difference of the row's states. The multi-node tanks of GSHPB, which keep ``"stop"``, hold the water
around their coil as a mean whatever the rest time, and so does a
step with reduced-duty charging withheld at its nameplate cut-out (it is the
step of ``"stop"``). If the tank
loses more at the stop than
``Q_min`` (a draw), the compressor is not held to that duty: it runs on, the
tank cools, the limit leaves it more, and the tank settles below the stop
where the limit's duty is the loss (R32, 35 °C outdoor, set points
62–65 °C, three 1200 s steps from 61.0 °C with a draw of 6 L/min of 40 °C
mixed water: the stop is 62.27 °C with 5.85 kW, and the tank settles at
60.1 °C, where the limit leaves 10.5 kW, with the compressor running
throughout). On the limit the compressor never delivers less
than ``Q_min``; a tank found above the stop of its step (the source warmed, or
a collector heated it, or the run was started there) waits until it has
cooled to it, and is held from then on. The heat of the hold in that step is
the one the step's closing balance needs to end at the stop: the loss at the
stop for the whole step, less the heat the tank gave up cooling to it. It is
taken from the boiler's own implicit tank balance, not from the straight line
the events use for the tank's free heat, and the same number decides whether
the compressor starts in that step at all, so that a tank whose free heat is
not a straight line (a subsystem) is not left without a start in a step its
own balance closes below the stop. Where that balance needs more than the
compressor gives at the stop's duty in what is left of the step, it runs
through what is left instead of cycling; the step then closes below the stop
with the compressor running, and the next step charges on from there. The
closing balance is asked only at a start the events give: it sets that
start's heat and can take the start back, but a step in which the events'
tank does not reach the stop has no start, even if the boiler's own balance
would pass the stop in it. The compressor then starts at the beginning of the
next step, as the event model has it for any switching point of a tank whose
free heat is not a straight line, with either option. The
events have the tank lose more while it is warmer than the stop; the implicit
balance that sets the end-of-step temperature takes the loss of the whole
step at that temperature. With this heat the 15 kW R32 unit at 35 °C
outdoor (set points 63–66 °C, kept as 63.0–63.3 °C, a draw of 0.6 L/min),
cooling from 62.78 °C to its stop of 62.2675 °C, ends the step in
which it gets there at the stop, and the run has one start, with 60 s, 600 s
and 3600 s steps. That heat is the closing
balance's, not the events', so it depends on the step length as that balance
does: a long step takes the loss of the cooling at the stop's temperature, a
run of short ones at the warmer temperatures the tank passes through. The
hour of this case delivers 3618.24, 3618.17 and 3618.17 kJ with 60, 600 and
3600 s steps -- 0.002 % apart -- and ends at the stop with all three. Where the tank reaches the stop in
the last moments of a step, so that by the closing balance it is not there
yet, the compressor starts in the next step. A step with reduced-duty
charging withheld holds at its nameplate cut-out with the kernel of
``"stop"``, which in the same situation counts a second
start.

The hold of GSHPB at a stop that the discharge limit sets depends on the step.
The boiler finds its stop anew in each step, against the ground as the step
finds it and with the compressor running the whole step. Where the speed floor
sets the stop, ground cooled by the hold moves it up a little and the hold goes
on. Where the discharge limit sets it, colder ground moves it down: the tank is
then above the stop of the next step, waits until it has cooled to it and
starts again, and each such start is counted. A longer step also finds colder
ground, and so a lower stop. That is the case of the 8 kW R32 unit on
undisturbed ground at 1 to 3.5 °C, where its stop lies between 60.21 °C (at
1 °C) and 63.23 °C (at 3.5 °C). From 4 °C up the speed floor sets its stop, as
it sets that of the default R290 unit on ground at 3 to 20 °C. Three hours of
the R32 unit from 54 °C without a draw, on ground at 3 °C:

.. list-table::
   :header-rows: 1
   :widths: 20 40 40

   * - steps
     - no minimum rest (default)
     - ``min_off_time_s=1800``
   * - 60 s
     - 1.122 kWh of heat, 82 starts
     - 1.112 kWh of heat, 6 starts
   * - 600 s
     - 1.117 kWh of heat, 2 starts
     - 1.107 kWh of heat, 6 starts
   * - 3600 s
     - 1.052 kWh of heat, 2 starts
     - 1.051 kWh of heat, 6 starts

Without a minimum rest 11 of the 180 rows of 60 s are withheld (``"cycle"``;
*Where it applies*): at such a stop the discharge is on its limit, and the
step's own cycle, which runs for a part of the step, can discharge slightly
above it. Give the unit's minimum rest time where the number of starts matters.

Where it applies
================

The events take the condensing limit's duty for the whole
stretch from the knee to the stop. That is the tank's
path only where the condensing limit is the limit that governs that stretch.
With a cold source another one can hold the compressor below it -- the source
fluid's freezing limit, the pressure-ratio ceiling, the outdoor coil at its
largest airflow, a discharge-temperature ceiling, the compressor's own speed
ceiling -- and a step integrated along the condensing limit would then
credit the tank with heat the cycle does not deliver. So the stretch is
qualified before it is used, once per source state
(:func:`tmhp.compressor_envelope.condensing_stretch`): the step's cycle is
solved at the knee, at the middle of the stretch and at the stop, each time
asked for the duty of the straight line there (*The limit as a duty*; with a
frosting coil, the line with its one frost correction). The stretch qualifies if
all three run, deliver that duty to 0.1 %
(:data:`tmhp.dynamic_context.DUTY_MATCH_RTOL`; where the condensing limit
governs, the R32 15 kW unit at 7, 15 and 35 °C outdoor delivers 1.000000 of
the duty asked at the knee and the middle, and 1.000100 at the stop, where
its compressor runs at its speed floor) and name no limit but the
condensing one. The source state is the one the smallest duty is found for,
and the verdict is kept with it: the outdoor air for ASHPB, the source water
for WSHPB, the ground as the step finds it for GSHPB (every step that gets to
the limit). That verdict depends on the machine and its source state alone --
not on the step, and not on where in the stretch the tank is. Whether a
given step of a qualified source state is withheld also depends on the step
itself, through the check of its own cycles described below.

With a frosting coil the knee depends on the frost of its own cycle, so the
check has to find it first. It starts from the coldest tank the knee can be
at, up to 1.5 K below it, and asks each cycle on the way for the nameplate
duty. A hotter tank only tightens the discharge limit and the pressure-ratio
ceiling. Where one of them holds a cycle on the way below that duty, or leaves
it no operating point, it does so at the knee too: the stretch does not
qualify, and the check ends there.

Where the stretch does not qualify, reduced-duty charging is **withheld** for
that step. The step is then solved exactly as ``"stop"`` solves it: the same
call of the kernel with the nameplate cut-out, the same cycle solves, the same
heat, electricity and labels. The thermostat band is not changed (it stays the
one the model was built with), so a call for heat above the nameplate cut-out
stands and is not met while the source state lasts. Two keys say what
happened: ``reduced_duty_fraction [-]`` is 0, and ``reduced_duty_withheld``
names what withheld the charging on every row in which the nameplate cut-out
then acted (the compressor stopped at it, or stayed off above it;
``hp_stop_reason == "condensing_limit"``). The name is the
``capacity_binding`` of the first cycle of the check that was held below the
duty asked (for example ``"source_fluid_freezing"``, ``"pressure_ratio"``,
``"outdoor_coil"``, ``"discharge_temperature"``; ``"compressor"`` for the
speed ceiling), or the ``failure_reason`` of the
first that did not run (for example ``"source_fluid_freezing"``,
``"discharge_temp_above_max"``); ``"no_smaller_duty"`` where no continuous
duty below the nameplate runs at all. On every other row the key is ``None``.
That includes every row whose stop was the boiling point
(``hp_stop_reason == "boiling_limit"``): a machine whose nameplate duty meets
the condensing limit at or above 100 °C (the WSHPB with R600a and
``T_cond_max = 108 °C``: nameplate cut-out 101.0 °C) never gets to that limit,
its steps are those of ``"stop"``, and nothing is asked about a stretch or
withheld.

Measured without a draw of hot water (``dhw_usage_schedule`` zero
throughout). The ASHPB cases are the 15 kW R32 and R290 boilers with the
default wet outdoor coil, one hour from 57.5 °C; the WSHPB case is the default
8 kW R290 boiler. Each of these source states gives the rows of a ``"stop"``
model with the same band, in every column of those rows and with no
tolerance; the band is set on that model after it is built, because
``"stop"`` caps set points above the cut-out at construction
(``tests/test_reduced_duty_charge.py``,
``tests/test_docs_limits_operating_page.py``):

- outdoor −11 °C, R290, with an outdoor coil of half the default conductance
  (``LMTD_ou_rated=13``), set points 70–72 °C. At the knee (66.67 °C) that
  coil, at the fan's largest airflow, lets the cycle deliver 14.7 of
  the 15 kW the condensing limit would leave, so ``reduced_duty_withheld ==
  "outdoor_coil"``. The compressor runs to the nameplate cut-out and holds
  the tank there, 455 to 461 s of run time in the hour: 67.99 °C,
  1.89 kWh of heat and 1.3 kWh of electricity, the same to the last digit
  shown with 60 s, 600 s and 3600 s steps;
- outdoor −15 °C, R290, set points 70–72 °C: on the way to the knee, at
  66.50 °C, the pressure ratio is at its ceiling ``PR_cycle_max`` of 11 and
  the cycle delivers 8.3 kW (``"pressure_ratio"``); 67.99 °C, 1.89 kWh and
  1.3 kWh at the three step sizes;
- outdoor −1 °C, R32, set points 60–62 °C: on the way to the knee, at
  55.58 °C, the discharge limit ``T_dis_max = 150 °C``, at the set superheat,
  holds the cycle at 13.5 kW (``"discharge_temperature"``); 57.99 °C,
  0.1298 kWh and 0.066 kWh at the three step sizes;
- outdoor −8 °C, R290, with a compressor ceiling of 100 rev/s
  (``rps_max=100``), set points 70–72 °C: at its ceiling the compressor
  delivers 14.6 kW at the knee (``"compressor"``); 67.99 °C, 1.89 kWh and
  1.2 kWh at the three step sizes;
- the 8 kW R290 WSHPB with source water at 4 °C and
  ``T_dis_max = None``, set points 75–76 °C (kept as 72.0–73.0 °C, the charging limit at the
  reference source), ten minutes from 68.1 °C: the source water's freezing
  limit leaves 3.2 of 8 kW at the knee (``"source_fluid_freezing"``), and the
  compressor stays off above the cut-out of 68.0 °C in 60 s steps and in one
  step alike. With source water at 3.1 °C no cycle runs at the knee, and the
  key carries the cycle's ``failure_reason``, also
  ``"source_fluid_freezing"``.

The check samples three points. A limit that acts only strictly between two
of them is not seen; the rule assumes that a limit which leaves the knee, the
middle and the stop alone leaves the stretch between them alone. A check of
each step stands behind that assumption, so that no row is credited with heat
its cycles did not deliver and no step under another limit is recorded as
reduced-duty charging: the cycles a step on the limit solves anyway -- one at
the mean of its full-duty stretch, one at the mean of its stretch on the
limit -- are read as the three qualification cycles are. Each has to deliver
the duty the events took there (the nameplate duty, the limit's duty) to the
same 0.1 %, and to name no limit but the condensing one in
``capacity_binding``. A step in which one does not, because it has no
operating point or another limit holds it, is withheld the same way, with
``reduced_duty_withheld == "cycle"`` where the stretch itself had qualified.
That goes for a full-duty cycle that fails outright too: whether the
compressor runs in that step, and with which cycle, is then what ``"stop"``
resolves (its own solves at its own mean and run time, and at the start of
the run where the cycle has no operating point at that mean).
Of the charges of the default machines measured here only that of the R32 GSHPB
on ground at 3 °C needed it (*Where the charge ends*). In the others the cycles
delivered 1.000000 of the duty asked where the compressor runs above its speed
floor, and 1.000100 where it runs at the floor: at the stop, and on the first
run of the case with a minimum rest, whose mean water temperature, 61.68 °C,
lies below the stop.

That second check is made at the means of the step's own stretches, and
those move with the step length and with the tank temperature the step
starts from. So where the assumption fails -- a limit that acts only between
the three sampled tank temperatures -- the charge **depends on the step
size**: a step is withheld if its cycle lands where that limit acts, and
charges on the condensing limit if it lands elsewhere. A constructed case
(default R290 WSHPB with
``T_dis_max = 97 °C`` and a compressor whose efficiency dips around
35 rev/s: ``eta_ov = (0.8 - 0.4 exp(-((rps - 35) / 3) ** 2)) (1 - f_loss)``
with the map's ``f_loss`` (``tests/test_reduced_duty_charge.py``); set points 72–73 °C; source water 16 °C, no
draw, one hour from 68.95 °C): at the knee (67.99 °C, 49.5 rev/s), the middle
(70.52 °C, 31.2 rev/s) and the stop (73.04 °C, 15.0 rev/s) the cycle delivers
the condensing limit's 8,000, 5,118 and 2,237 W, and the stretch qualifies.
Between the knee and the middle the discharge limit holds the cycle below that
duty (seen at the points the steps solved, 69.35 to 70.26 °C;
``capacity_binding == "discharge_temperature"``).
With 60 s steps the first step's stretch on the limit has its mean at
69.41 °C, is asked for 6,377 W and delivers 5,381 W, and the step is withheld
(``reduced_duty_withheld == "cycle"``, the row of ``"stop"`` with the same
band: the compressor stays off above the nameplate cut-out). The tank cools
a little in each such step; after 21 of them one step's cycle is clear of the
limit and charges, to 69.75 °C, and the cycles of the steps after it land on
the limit again. Steps of 600 s and 3600 s have their means elsewhere and
charge at once:

.. list-table::
   :header-rows: 1
   :widths: 16 20 20 22 22

   * - steps
     - tank after the hour
     - heat
     - electricity
     - rows withheld
   * - 60 s
     - 69.53 °C
     - 0.1084 kWh
     - 0.0441 kWh
     - 59 of 60
   * - 600 s
     - 72.67 °C
     - 0.4783 kWh
     - 0.2010 kWh
     - 0 of 6
   * - 3600 s
     - 72.67 °C
     - 0.4783 kWh
     - 0.2010 kWh
     - 0 of 1

The 60 s run ends the hour 3.14 K cooler and delivers 23 % of the heat and
22 % of the electricity of the longer ones. For the default WSHPB, on whose
charge the condensing limit governs throughout, runs of 60 s and 3600 s steps
differ by 0.02 K, 0.01 % of the heat and 0.3 % of the electricity (one hour
from 50 °C, set points 70–72 °C).
Every row is still consistent in itself -- none is credited with heat its cycle did not deliver, and each
withheld row is the row of ``"stop"`` -- but the run as a whole is not the
same run at two step sizes, and none of them follows the unit along the limit
that actually holds it there. The rows do not identify the situation. On the
60 s rows ``reduced_duty_withheld`` is ``"cycle"``, and that value says only
that a cycle did not run as required and gave no name of its own. It is
written for a step of a qualified stretch whose own cycle -- on the limit, or
at the full duty below the knee -- has no operating point, names another
limit, or misses the duty the events took by more than 0.1 % either way:
less, as here, or more, as a compressor at its speed floor does beyond the
bound given under *Where the charge ends*. It is also written where the
stretch itself did not qualify because one of its three cycles did not run
without a ``failure_reason``, or carries ``"cycle"`` as its
``capacity_binding``. So the value proves neither that the stretch qualified
nor that a limit lies between the sampled points; here both were established
by solving the cycles (the three of the check, and the step's own with what
it was asked, what it delivered and its ``capacity_binding``). And the 600 s
and 3600 s rows say nothing at all, because their cycles did not land on the
limit: a run without that value is not shown to be free of one
(``tests/test_reduced_duty_charge.py`` pins this case). More sampling points
would move the gap, not close it, because the model does not follow another
limit inside the step (*What it does not cover*).

Which source states those are depends on the machine. The verdict is the
stretch check's, so it depends on the machine and the source state alone, not
on the step, the tank temperature or the set points. The tables below give it
for the default machines on the default compressor map at every whole degree
of the source in the range named; the ASHPB has the default wet
outdoor coil and frost correction at the default outdoor humidity of 84 %
(``tests/test_docs_limits_operating_page.py`` solves the degrees on both
sides of each edge). They say nothing about temperatures outside those
ranges or about other humidities. With the dry outdoor coil
(``outdoor_wet_coil=False``) the R290 edges are the same and the R32 ones are
others; :doc:`/concepts/models/ashpb` gives them.

.. list-table:: The 15 kW ASHPB, outdoor air from −30 to 45 °C
   :name: charging-verdicts-ashpb
   :header-rows: 1
   :widths: 40 30 30

   * - verdict
     - R290
     - R32
   * - qualifies
     - −12 to 45 °C
     - 2 to 45 °C
   * - withheld, ``"discharge_temperature"``
     - none
     - −3 to 1 °C
   * - withheld, ``"pressure_ratio"``
     - −16 to −13 °C
     - none
   * - withheld, ``"discharge_temp_above_max"`` (no cycle at the knee)
     - none
     - −19 to −4 °C
   * - withheld, ``"pr_above_max"`` (no cycle at the knee)
     - −30 to −17 °C
     - −30 to −20 °C

At 2 and 3 °C the discharge limit sets the end of the R32 unit's stretch
(61.54 and 62.66 °C), from 4 °C up the speed floor does. From −3 to 1 °C the
discharge limit holds a cycle of the check below the nameplate duty, at the
knee or on the way to it (7.3 kW at −3 °C, 14.9 kW at 1 °C), and colder than
that the first cycle on the way does not run. For the R290 unit it is the
pressure ratio at its ceiling that holds such a cycle in cold air (14.5 kW at
−13 °C, 4.9 kW at −16 °C). Where the first cycle does not run the
verdict is its ``failure_reason``. Below the cut-out the pressure
ratio then stops the compressor or keeps it off, and whether the tank gets
to the cut-out first depends on the step. The R290 unit at −17 °C, set
points 70–72 °C, one hour from 60 °C without a draw, stops at 65.95 °C in
60 s steps, and its rows carry the ``failure_reason`` ``"pr_above_max"`` and
no ``reduced_duty_withheld``; in 900 s steps it reaches the cut-out of
67.99 °C, and the rows on which the cut-out acted have
``reduced_duty_withheld == "pr_above_max"``. So has a tank above the
cut-out, where the compressor stays off while the call stands.

.. list-table:: The 8 kW R290 WSHPB and GSHPB
   :name: charging-verdicts-wshpb-gshpb
   :header-rows: 1
   :widths: 36 24 40

   * - machine (source, range)
     - qualifies
     - withheld
   * - WSHPB (source water, 2 to 30 °C)
     - 6 to 30 °C
     - 2 to 5 °C (``"source_fluid_freezing"``: 6.1 of 8 kW at the knee at
       5 °C, 3.2 kW at 4 °C, no cycle at 3 °C)
   * - GSHPB (undisturbed ground, 3 to 20 °C)
     - 3 to 20 °C
     - none

What qualifying adds, against a ``"stop"`` model built with the same set
points (which it caps at the cut-out), one hour from 50 °C without a draw in
60 s steps, set points 60–62 °C for R32 and 70–72 °C for R290: with outdoor
air, source water or undisturbed ground at 10 °C the charge goes on to the
upper set point, and the hour ends 4.0 K warmer and delivers 0.71 kWh more
(15 kW units) or 0.47 kWh more (8 kW units). Where the stretch ends below the
upper set point, as in warm air, it adds less: the R32 unit at 40 °C outdoor
stops at the end of the stretch, 60.93 °C, and ends the hour 3.2 K warmer
with 0.56 kWh more. Where it is withheld the run differs from that ``"stop"`` model only by
the band it keeps. Where the compressor gets to the cut-out the call stands,
and the compressor holds the tank there instead of letting it cool: 0.01 to
0.04 kWh more. Where it does not (``"pr_above_max"``, and source water at
3 °C), the two runs differ by less than 0.0001 kWh in heat and in
electricity.

The qualification is strict about the knee. A compressor that falls short of
the nameplate duty there by more than 0.1 % at its speed ceiling withholds the
charging (``"compressor"``), although only the lower end of the stretch is
affected. With the default ceiling of 120 rev/s that does not occur for the
machines above: the knee cycle runs at 112.3 rev/s at most (R290 at
−12 °C), and in colder air another limit holds it first. It does occur for a compressor given a lower ceiling (``rps_max``):
the 15 kW R290 unit with 100 rev/s is withheld as ``"compressor"`` from −13
to −7 °C (14.95 kW at the knee at −7 °C), with 110 rev/s from −13 to −12 °C
(14.7 kW at −12 °C); in colder air the pressure ratio holds both. The reason for the strictness is the step size. Below the tank temperature at which the ceiling's duty meets the
condensing limit a step has one duty for its whole full-duty stretch, the one
its cycle delivers at that stretch's mean, while the ceiling's duty falls as
the tank warms. A knee accepted there would make the time on the limit and
the electricity of a charge depend on the length of the steps.

Electricity
===========

Along the stretch on the limit the condensing pressure is the
limit's; only the duty changes, from ``hp_capacity`` down to ``Q_min``. A step
that spends time there solves one more cycle, at the stretch's mean tank
temperature and the limit's duty at it -- which is the stretch's mean duty
exactly, the limit being linear in the tank temperature. That is the midpoint
rule in the one variable that varies, as the full-duty stretch is the midpoint
rule in the tank temperature. Its error is the curvature of the power over the
duty (the power is close to linear in it: 0.33–0.35 W per W from 15 to 5 kW
for the R32 unit) times the spread of the duty inside one step. Measured on a
whole charge from 50 °C, 3600 s against 60 s steps: −0.14 % (ASHPB R32 at
15 °C outdoor), −0.32 % (ASHPB R290 with its default wet coil, frosting at
0 °C), −0.51 % (GSHPB R290), −0.33 % (WSHPB R290). A step that does not reach the cut-out is
solved exactly as with ``"stop"``. One that does costs one cycle per stretch
(two for a step with both, as observed on the four charges above), and the
first such step of a source state also pays for the stretch: the cycle at the
knee, then the search for the stop (three solves where the speed floor sets it,
14 where the discharge limit does in the case under *Where the charge ends*),
then the cycles at the middle and at the stop. ASHPB and WSHPB keep the result
per source state; GSHPB, whose source is the ground as the step finds it, pays
it in every step that gets to the limit. A stretch that fails at the knee costs
that one cycle and no search. In frosting air the check also has to find the
knee: two or three solves more where the stretch qualifies, and 2 to 11 in all
where the discharge limit or the pressure ratio withholds it. The knee is
looked for only where the compressor runs, or is called, with the tank at or
above the coldest knee that air allows; with a lower set point above the knee
every call needs it.

Cycle solves and CPU time of the 15 kW ASHPB with its default wet coil, on one
thread of a Linux server that was running other work (the counts are exact, the
times are the range of three runs):

.. list-table::
   :header-rows: 1
   :widths: 48 26 26

   * - run
     - ``"stop"``
     - ``"reduce_duty"``
   * - one day of 60 s steps, R290, set points 60–65 °C
     - 27 solves, 0.5–0.6 s
     - 27 solves, 0.5–1.1 s
   * - the same day, R32, default set points
     - 837 solves, 12–13 s
     - 9,927 solves, 129–154 s
   * - 14 winter days of 1 h steps, R290, set points 70–72 °C
     - 294 solves, 3–6 s
     - 1,656 solves, 21–30 s
   * - the same days, R32, set points 60–62 °C
     - 1,375 solves, 9–19 s
     - 4,700 solves, 57–60 s

The day is the one of
:doc:`Simulate a day of hot water use </tutorials/realistic-dynamic-simulation>`.
Its set points with R32 lie above the knee, and its outdoor temperature
changes every minute, so nearly every step solves a stretch of its own.
An outdoor temperature held over several steps needs one stretch for all of them.

A wet suction (``x_suction_min`` below 1, :ref:`suction-cooling-option`; off by
default) makes the solves slower wherever the discharge limit binds, because
each candidate above the limit is then solved again for its suction state. With
``x_suction_min=0.9`` the R32 unit takes about 0.25 s per solve at −8 and −2 °C
outdoor, against about 0.015 s in the day above, and so about 3 s for a step on
the limit.

The row
=======

A step with both stretches reports the run-time-weighted mean of
their two cycles for every rate (heat, power, flow), ``cop_ref`` and
``cop_sys`` as the ratios of those means, and the state quantities
(temperatures, pressures, speed) of the stretch that ran longer
(:func:`tmhp.dynamic_context.merge_running_rows`). ``reduced_duty_fraction
[-]`` is the part of the step run on the limit; ``capacity_clamped``,
``capacity_binding == "condensing_temperature"``, ``Q_max [W]`` (the mean
running duty) and ``Q_request [W]`` are written as on any reduced step, so the
end-of-run summary counts these steps as run below the request.
``reduced_duty_withheld`` is ``None`` on such a row; a row with reduced-duty
charging withheld is the row of ``"stop"`` with that key set (*Where it
applies* above).

What it does not cover
======================

Source states in which another limit than the
condensing one governs somewhere between the knee and the stop:
there the charge ends at the nameplate cut-out, as with ``"stop"``, although
``analyze_steady`` and a real inverter unit would go on at the duty that other
limit leaves. That duty is not followed inside a step (it is not a straight
line in the tank temperature, and it can end abruptly). Where the discharge
limit sets the stop, the duties it would still leave above that temperature are
not followed either. The
multi-node tanks of GSHPB keep the stop: the
water around their coil has its own cut-out, at which the compressor already
holds it, and the constructor refuses ``"reduce_duty"`` with them. With a
frosting outdoor coil (ASHPB) the limit binds the frost-free cycle and the
delivered heat is its mean over frosting and defrost, still a straight line in
the tank temperature; the frost state is the nameplate's, as on every step.
The dynamic run stops at the least duty the speed floor delivers, the
``Q_min [W]`` ``analyze_steady`` reports on the off row of a smaller request.
