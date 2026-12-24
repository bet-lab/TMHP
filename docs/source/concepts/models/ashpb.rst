.. rst-class:: model-theory

============
ASHPB theory
============

.. |ashpb| raw:: html

   <span class="glossary" data-term="ashpb">ASHPB</span>

For a working example and the main inputs, see the :doc:`ASHPB guide </models/ashpb>`.

Overview
========

|ashpb| (air-to-water) solves the closed refrigerant cycle every step against an
outdoor coil (ε-NTU air-side) and an external plate condenser through which
tank water is circulated (:ref:`ashpb-tank-hx`). The
class is :class:`tmhp.AirSourceHeatPumpBoiler`. Three composed
variants extend it with subsystems:

- :class:`tmhp.ASHPB_STC_preheat` — STC heats the mains feed before it
  reaches the tank.
- :class:`tmhp.ASHPB_STC_tank` — a pumped collector loop charges the
  tank, with a storage high limit.
- :class:`tmhp.ASHPB_PV_ESS` — PV generation + battery storage routes
  electricity to the compressor and auxiliaries before drawing grid.

.. figure:: ../../_static/system_schematic.png
    :name: ashpb-system-diagram
    :alt: ASHPB system with outdoor unit, refrigerant loop, hot-water
        tank, and mixing valve.
    :align: center
    :width: 100%

    The ASHPB system: outdoor unit, refrigerant loop, hot-water tank and
    mixing valve. ASHPB is the family compared with air-to-water
    catalogues; the other TMHP source and demand-side families reuse the
    same compressor / expander / heat-exchanger cycle core.

Tank thermostat
===============

The :ref:`R32 thermostat warning <first-cycle-warning>` is expected.
To simulate a changing demand, follow the :doc:`24-hour example </getting-started/first-dynamic-simulation>`.

In a dynamic run the compressor cycles between ``T_tank_w_lower_bound``
and ``T_tank_w_upper_bound`` (requested defaults of 60 / 65 °C). The thermostat is followed
inside each step, so a step reports the fraction of it the compressor ran
(``runtime_fraction [-]``), its starts (``hp_starts [-]``) and heat and
power averaged over the step; ``min_on_time_s`` / ``min_off_time_s``
(default 0) hold the compressor to a minimum run and rest time. See
:ref:`time-step-and-thermostat`.

The upper set point has to lie inside the compressor envelope of the
refrigerant: the cycle condenses at the tank temperature plus the condenser
approach, and the envelope ends at ``T_cond_max`` (R134a 80 °C, R290 75 °C;
R410A, R32 and R407C 65 °C, see :doc:`/results/operating-limits`).
The constructor lowers an upper set point above the end of the charge at the
reduced duty (below) and issues a ``tmhp.OperatingLimitWarning``: for R32 and
R410A, the requested 60–65 °C becomes 60–63.2 °C.
``analyze_steady`` against a hotter tank returns a reduced duty
(``capacity_binding == "condensing_temperature"``) or the off state with
``failure_reason == "condensing_temp_above_max"``.

The *envelope stop* is the saturation temperature at the condensing-limit
pressure (the bubble point for a blend) less ``hp_capacity / K_tank_hx``
(``K_tank_hx``: the heat the tank heat exchanger carries per kelvin of
condensing temperature above the tank water, :ref:`ashpb-tank-hx`). There the
compressor reduces its duty and charges on, or with
``condensing_limit_control="stop"`` ends the charge. The in-step thermostat
stops the compressor at the end of the charge whatever ``min_on_time_s`` says,
as in :doc:`gshpb` and :doc:`wshpb`: a protection stop outranks the minimum run
time. The step is a normal one (``failure_reason == "none"``) with
``hp_stop_reason == "condensing_limit"``; ``hp_stop_reason`` is on every
dynamic row and ``None`` elsewhere. The
:doc:`two-hour example </getting-started/first-dynamic-simulation>` gives the
tank temperatures with either option.
``ASHPB_PV_ESS``,
``ASHPB_STC_preheat`` and ``ASHPB_STC_tank`` inherit the step and behave the
same (a collector may still heat the tank beyond the stop, up to its own
storage limit).

.. _ashpb-reduced-duty-charging:

Charging past the cut-out at reduced duty
-----------------------------------------

Where the *nameplate* duty meets the condensing limit an inverter unit slows
its compressor and keeps charging. A fixed-speed unit, or one whose controller
ends the charge on its high-pressure protection, stops. ``analyze_steady`` reports that reduced duty against a hotter
tank; on a frosting outdoor coil a dynamic run holds one frost correction over
the whole stretch, so with the default frost correction its duty can lie below
the steady one (:ref:`Charging at the condensing limit <reduced-duty-charging>`).
``condensing_limit_control`` chooses between the two:

(The figures of this section are those of the dry outdoor coil,
``outdoor_wet_coil=False``. With the default wet coil
(:ref:`ashpb-wet-outdoor-coil`) at 84 % outdoor humidity the stretch ends
0.10 / 0.21 / 0.85 K lower: 63.19 / 62.82 / 61.42 °C at 7 / 15 / 35 °C outdoor.)

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - value
     - a dynamic run
   * - ``"stop"``
     - ends the charge at the envelope stop above; the set points are capped
       there.
   * - ``"reduce_duty"`` (default)
     - runs on past the envelope stop at a duty that falls along a straight
       line in the tank temperature, down to the smallest duty the compressor
       runs at continuously. Without frost on the outdoor coil the line is the
       duty that condenses on the limit, ``K_tank_hx (T_reach − T)``
       (``T_reach``: ``T_cond_max`` as the cycle's bubble point). On a
       frosting coil it is the mean over frosting and defrost, with one frost
       correction ``m`` and one defrost heat ``Q_defrost`` held over the
       stretch, ``m K_tank_hx (T_reach − T) − Q_defrost``; the stretch's
       cycles, solved with their own frost, condense at the limit or below
       it. The charge ends at the hottest tank at which the compressor runs at
       the line's duty: ``T_reach − Q_min / K_tank_hx`` without
       frost, ``T_reach − (Q_min + Q_defrost) / (m K_tank_hx)`` on a frosting
       coil, where ``Q_min`` is the duty at the speed floor, or the larger one
       at which the discharge reaches ``T_dis_max`` first. The set points are
       capped at the first, evaluated at the rating
       point's outdoor air (``charge_limit_reference_C``).

Past the envelope stop the tank approaches ``T_reach`` as a first-order lag
with the time constant ``C_tank / K_tank_hx`` (295 s for the default tank and
a 15 kW unit), far shorter than an hourly step. The in-step thermostat follows
it in closed form, so the charge below comes out the same at any step; see
:ref:`Charging at the condensing limit <reduced-duty-charging>` for the method,
its error, and where that stops holding (a tank that loses much of the
compressor's heat) or does not apply (another limit than the condensing one
on the way, below). A row of such a run
has ``reduced_duty_fraction [-]`` (the part of the step run on the limit), and
a step that ran there reports ``capacity_clamped == "max"`` and
``capacity_binding == "condensing_temperature"``, as the steady solve does.

R32, 15 kW, set points 60–62 °C, 15 °C outdoor, one hour from 50 °C without a
draw:

.. list-table::
   :header-rows: 1
   :widths: 30 35 35

   * - ``condensing_limit_control``
     - ``"stop"``
     - ``"reduce_duty"``
   * - thermostat band
     - 55.99–57.99 °C (capped, warning)
     - 60–62 °C (as asked)
   * - highest tank temperature of the hour (where the charge ends; 60 s steps)
     - 57.99 °C
     - 62.00 °C
   * - tank at the end of the hour (the tank cools after the charge)
     - 57.77 °C
     - 61.77 °C
   * - compressor run time
     - 337 s
     - 589 s (252 s on the limit)
   * - heat / electricity
     - 1.405 / 0.446 kWh (COP 3.15)
     - 2.111 / 0.689 kWh (COP 3.07)

With 60 s, 600 s and 3600 s steps the ``"reduce_duty"`` run ends the hour
within 0.006 K, 0.005 % of heat and 0.11 % of electricity of one another. That is
this tank (loss coefficient 1.15 W/K) and this limit. A tank that loses heat
fast depends on the step with either option, because a step's tank
temperature is one implicit solve with the loss at its end: 0.02 K and 0.02 %
of heat at 4.6 W/K, 0.2 K and 1.8 % at 76.65 W/K, against a run with fine
steps (0.1 K and 0.3 % with ``"stop"``).

The smallest continuous duty depends on the outdoor air: warmer air gives the
compressor denser suction gas, so more duty at its lowest speed, and the limit
is met at a colder tank (63.30 °C at 7 °C outdoor, 62.27 °C at 35 °C for the
machine above). The thermostat's cap is evaluated once, at the outdoor
temperature of the rating point (``charge_limit_reference_C``); each step
applies the stop of its own outdoor state, and where that lies below the set
point the compressor stops there (``hp_stop_reason == "condensing_limit"``;
``"boiling_limit"`` where the stop that acted was 100 °C, which a refrigerant
with a limit above about 101 °C reaches first). While the call stands it then
holds the tank at the stop -- the tank thermostat switching the compressor at
the stop with no differential, at the duty it runs there, reported as one run:
one start, ``runtime_fraction [-]`` the share of the time it is on, and a
carried state that says "running" since that start -- or, with a minimum rest
time (``min_off_time_s``), rests for that time and restarts, each restart a
counted start. A tank that is above the stop of its step (warmer air has
lowered the stop, or the run starts there) cools to it first and is held from
then on, as one start (the R32 unit with set points of 63–66 °C, capped with a
warning to 63–63.30 °C at the rating point's 7 °C outdoor air, from 62.78 °C
at 35 °C outdoor, with a draw of 0.6 L/min of 40 °C mixed water,
``dV_mix_w_out`` 1e-5 m³/s: the stop is 62.27 °C, and the run has one start
with 60 s, 600 s and 3600 s steps; without the draw the tank cools only to
62.50 °C in an hour and the compressor does not start). With a frosting coil
the limit binds the frost-free cycle and
the heat delivered is its mean over frosting and defrost.

All of this covers the outdoor states in which the condensing limit is the
limit that governs the stretch from the envelope stop to the charging limit.
Each outdoor state is checked for it once, with three cycles: at the start of
the stretch (the envelope stop, or a colder tank on a frosting coil), at its
middle and at its end, each asked for the duty the line gives there. (On a
frosting coil the check finds that start from a colder tank, and ends there if
the discharge limit or the pressure-ratio ceiling, which a hotter tank only
tightens, already holds the cycle.) If one of them does not run, delivers
another duty (by more than 0.1 %) or names another limit, reduced-duty
charging is **withheld** in that outdoor state: the step is solved exactly as
``"stop"`` solves it, ending the charge at the envelope stop, with
``reduced_duty_fraction [-]`` 0 and ``reduced_duty_withheld`` naming what
withheld it on the rows in which the envelope stop acted. The thermostat band
is not capped again, so the call above the envelope stop stands. The three
cycles are a sample of the stretch. Each step that charges on the limit also
checks its own cycles the same way, at the mean of its own stretch, and is
withheld alone if one fails (``reduced_duty_withheld == "cycle"``, a value
that names no limit and is written in other situations too;
:ref:`Charging at the condensing limit <reduced-duty-charging>` lists them). So the verdict of an outdoor state does not depend on the step.
Where another limit acts only between the three sampled tank temperatures,
however, which steps are withheld does depend on the step size, and so does
the charge: in the constructed case of
:ref:`Charging at the condensing limit <reduced-duty-charging>` 60 s steps deliver 24 % of
the heat of 600 s steps. None of the default machines' charges measured does
this.

The table gives the verdict of each whole
degree from −30 to 45 °C outdoor for two 15 kW units with the dry coil
(frost and defrost on, as by default); temperatures outside that range are
not covered.

.. list-table:: Reduced-duty charging of the 15 kW units with the dry coil, by outdoor temperature
    :header-rows: 1
    :widths: 40 30 30

    * - Verdict
      - R290, set points 70–72 °C
      - R32, set points 60–62 °C
    * - qualifies
      - −12 to 45 °C
      - 5 to 45 °C
    * - withheld, ``"discharge_temperature"``
      - none
      - −1 to 4 °C
    * - withheld, ``"pressure_ratio"``
      - −16 to −13 °C
      - none
    * - no run (``"discharge_temp_above_max"``)
      - none
      - −18 to −2 °C
    * - no run (``"pr_above_max"``)
      - −30 to −17 °C
      - −30 to −19 °C

The R32 unit's discharge limit holds the cycle below the nameplate duty from
−1 to 4 °C, and no duty runs against it from −18 to −2 °C
(``"discharge_temp_above_max"``). The frost correction, which raises the duty
of the running cycle, moves that edge: with ``defrost=False`` the unit
qualifies from 3 °C up. The pressure-ratio ceiling leaves the R290 unit less
than the nameplate duty from −16 to −13 °C (``"pressure_ratio"``).
Colder still, no cycle runs at the envelope stop. A tank just below the stop
then has rows with ``failure_reason == "pr_above_max"`` and no
``reduced_duty_withheld``; a tank above it, where the compressor stays off
while the call stands, has ``reduced_duty_withheld == "pr_above_max"``. (For
the R32 unit at −19 °C it is ``"discharge_temp_above_max"``: the check starts
at a tank colder than the stop, where that limit refuses the cycle first.)
A low discharge-temperature limit withholds the
charging too (``"discharge_temperature"``), and so does the compressor's
speed ceiling where that is lower than the default 120 rev/s (the R290 unit
with ``rps_max=100``: ``"compressor"`` from −13 to −6 °C).
R32, 15 kW, −1 °C outdoor, set points 60–62 °C, one hour from 57.5 °C:
57.99 °C, 0.1298 kWh of heat and 0.067 kWh of electricity with 60 s, 600 s
and 3600 s steps alike, the rows of ``"stop"`` with
``reduced_duty_withheld == "discharge_temperature"``
(:ref:`Charging at the condensing limit <reduced-duty-charging>` has the rule, the table of source
states and the other cases).

``analyze_steady`` is not changed by the option. The dynamic run's floor is
the least duty the speed floor delivers, the ``Q_min [W]`` ``analyze_steady``
reports on the off row of a smaller request.

**Which control each option stands for.** The two
options are two kinds of control found in manufacturers' manuals:

- ``"reduce_duty"`` is an inverter compressor's high-pressure limiting. Above
  a set condensing pressure the controller lowers the compressor's frequency
  limit in steps and releases it when the pressure falls (Daikin ERQ service
  manual: above 3.04 MPa; Mitsubishi City Multi: the frequency is lowered
  every 30 s while the high pressure is above its limit). The option follows
  that as a continuous duty. It starts where the nameplate duty condenses on
  ``T_cond_max`` (57.99 °C for the R32 unit above without frost, a colder
  tank with it), lowers the duty by ``K_tank_hx`` (2.14 kW) per kelvin of tank, and
  ends where the least duty the compressor's speed floor delivers condenses
  on the limit (63.30 / 63.03 / 62.27 °C at 7 / 15 / 35 °C outdoor) or at
  the set point.
- ``"stop"`` is a fixed-speed unit, which its high-pressure switch stops, or
  a domestic-hot-water controller whose highest heat-pump tank temperature
  (the "HP MAX" setting of Daikin Altherma controllers, for one) is the
  nameplate cut-out.
- Real units heat a tank above the heat pump's reach with an electric
  booster heater. The boilers have none, so a set point above the end of the
  charge is capped (with a warning), and the heat a booster would add is not
  in the results.

The start is the protection limit itself: no data was found on the margin
between the pressure at which a controller starts limiting and the pressure
of its high-pressure switch. The end is the duty at the speed floor; it has
not been compared with the manufacturers' published envelopes (the highest
leaving water temperature by outdoor temperature).

To model a unit that stops, give ``condensing_limit_control="stop"``. With the
default ``"reduce_duty"``:

1. An outdoor state that withholds the reduced duty breaks the charge. The
   15 kW R290 unit with the dry coil and set points of 70–72 °C, one hour
   from 60 °C, reaches
   72.00 °C with 2.114 kWh at −12 °C but stops at 67.99 °C with 1.456 kWh at
   −13 °C (``reduced_duty_withheld == "pressure_ratio"``). The R32 unit's
   charge ends at 57.99 °C from −1 to 4 °C outdoor, or from −1 to 1 °C with the
   default wet coil, although its set points stay above that. In colder air the
   discharge limit stops it at a colder tank. With the wet coil and 60 s steps
   from 50 °C the charge ends at 56.89 °C at −2 °C and at 53.21 °C at −5 °C,
   and the unit does not start at −10 °C.
2. A step that meets the limit costs more cycle solves, most of all where the
   outdoor air changes from step to step
   (:ref:`Charging at the condensing limit <reduced-duty-charging>` has the
   measured run times).
3. The start and the end move with the refrigerant's limits of the compressor
   envelope (:doc:`/results/operating-limits`).
4. ``GroundSourceHeatPumpBoiler`` with a stratified or hybrid tank stops at
   the envelope stop and refuses ``"reduce_duty"``.

Figures of the R32 example (the hour, the two cycles on a T-h diagram, and
the start and end by outdoor temperature) are in
``validation/reduced_duty_charge/``.

Steady state below the minimum capacity
=======================================

A request without an operating point is not run, as in :doc:`ashp`
(:mod:`tmhp.min_capacity`). There is no minimum output set beforehand: each
request is searched for an operating point that delivers it, at or above
``rps_min``, with the outdoor fan inside its airflow range and the cycle
inside the compressor envelope. Where there is none, ``analyze_steady``
returns the off row of the point — no heat, no power, NaN COP — and says why:

- ``failure_reason == "compressor_min_speed"``, ``capacity_clamped ==
  "min"`` and ``capacity_binding == "compressor"`` where the compressor at
  its minimum speed delivers more than the request at every outdoor approach
  tried.
- ``Q_request [W]`` is the request and ``Q_ref_tank [W]`` zero: the whole
  request is unmet.
- ``Q_min [W]`` is the least of those minimum-speed deliveries, a diagnostic;
  NaN on every other row.

On the speed floor the outdoor fan still has a range to choose from, and each
airflow is a machine that delivers a different heat. None of them is an
operating point of a smaller request, so the search ranks them after every
operating point and, among themselves, by the heat they deliver: it moves
towards the approach at which the floor delivers least, next to which lie
the operating points of a small request (the coil turned down to its smallest
airflow). Among the operating points of a request the ranking is the least
``E_tot``, at any tank temperature: a request that the most efficient floor
approach delivers runs there. Just above the least floor delivery the only
operating points are such turned-down coils, and the COP falls. The default
15 kW unit (R290) at 7 °C outdoor air and 84 % relative humidity against a
45 °C tank: the least floor delivery is 3.95 kW, and 4.0 kW runs at a COP of
3.41 with the outdoor fan at 0.26 m³/s, against 3.54 at 4.4 kW with the fan
at 0.39 m³/s.

At a large lift the discharge temperature ends the range that runs. The
suction stays dry at the set superheat by default, so the discharge limit
(:doc:`/results/operating-limits`) holds the cycle below the nameplate duty
before the pressure-ratio ceiling does. The default 15 kW unit with R32
against a 55 °C tank at −3 °C outdoors runs from its speed floor (2.57 kW) to
about 10.1 kW, where the discharge reaches its 150 °C limit; a larger request
runs at that smaller duty (``capacity_binding == "discharge_temperature"``).
At −4 °C no duty runs: every request from 0.5 to 15 kW is off with
``failure_reason == "discharge_temp_above_max"``. Where the limits that
refuse the duty from above (the pressure ratio, the outdoor coil, the
condensing temperature, the discharge temperature) meet one from below (the
speed floor, or the discharge temperature at low speed, where the efficiency
falls), no duty runs, and each request is off; no larger duty is run in
place of a request refused from below. The reason is that of the limit that
refused the request, or the discharge or the condensing temperature where it
refuses the smallest duty tried. ``x_suction_min`` below 1 describes a unit
that cools its suction to hold the discharge temperature
(:ref:`suction-cooling-option`).

.. note::

   The declared COP of an EN 14825 part-load condition belongs to the
   declared capacity at that condition — the unit running at its lowest step
   when the load is below it — and the standard applies a cycling degradation
   afterwards, in the bin calculation. The model applies none: compare a
   certified part-load COP with the row of its declared capacity, which runs
   continuously.

A dynamic run uses the tank thermostat: it switches the compressor, which
runs at ``hp_capacity`` (or the duty a limit leaves, never below the least
duty the speed floor delivers) for ``runtime_fraction [-]`` of a step. The
tank stores what the compressor delivers, so no request without an operating
point arises there. This control is not part of the rule above.

Frost and defrost
=================

``AirSourceHeatPumpBoiler`` charges the tank under the frost adjustment that
both air-source models share (:doc:`/concepts/shared/frost`). Each steady row,
and the running cycle of each dynamic step, is the mean over frosting and
defrost of the outdoor coil, with the adjustment evaluated by default at the
evaporating temperature of the operating point.

Default compressor efficiencies
===============================

A bare ``AirSourceHeatPumpBoiler`` takes its compressor from the default maps
of :mod:`tmhp.compressor_efficiency` (coefficient set
``ossorio-r290-2026-11-30``): the volumetric efficiency ``eta_v`` sets the
mass flow, the overall efficiency ``eta_ov`` the electrical input
``E_cmp = m_dot (h_2s - h_1) / eta_ov``, and the heat-loss share ``f_loss``
the heat the shell gives off, ``Q_cmp_loss = f_loss E_cmp``; the discharge
enthalpy follows from the energy balance. Every family takes the same
maps, whatever its refrigerant and compressor: they are fitted to 134
measured points of one 46 cm³/rev R290 scroll, not to heat-pump catalogues,
and are evaluated at the pressure ratio, the shaft speed in rev/s and the
evaporating saturation temperature. They are fitted on the power of
compressor and inverter together, so ``E_cmp [W]`` is the inverter input;
there is no separate drive model. The maps, their data and their limits are
described in :doc:`/validation/compressor-maps` and in the coefficient archive
``validation/coefficients/ossorio-r290-2026-11-30/`` (its README).

.. warning::

   The data of the maps span 30–110 rev/s and a hull in pressure ratio and
   evaporating temperature. The model's operating range (``rps_min`` =
   15 rev/s, ``rps_max`` = ``max(120, 1.5 × rps_rated)``, ``PR_cycle_max`` =
   11) reaches outside it, and outside it the maps are followed as they are
   -- nothing is held -- with ``efficiency_extrapolated`` set on steady
   results. That is the case at every speed below 30 rev/s and above
   110 rev/s. Applied without calibration, the defaults come close to the
   air-to-water catalogues of :doc:`/validation/index` on average (COP bias
   +1.1 %: low where the coil frosts, high in warm, humid air). With R32 the
   default 15 kW unit does not deliver its nameplate duty in the A−7/W55 and
   A−15/W55 rows of ``operating_range()`` (the EN 14511 water boundary: water
   entering at 47 °C and leaving at 55 °C at the nameplate duty): the
   discharge limit ``T_dis_max`` (150 °C) holds it at 12.1 kW in the first, at
   a pressure ratio of 6.75, and turns it off in the second. Without the limit
   (``T_dis_max=None``) it delivers the 15 kW and discharges at 160 and 190 °C
   there. The suction stays dry at the set superheat (with
   ``x_suction_min`` below 1 it is cooled at the limit instead); a
   request the limit refuses runs at a smaller duty the search finds
   (``capacity_clamped == "max"``), or is off when there is none (see
   :doc:`/concepts/shared/compressor`).

A model takes no efficiencies of its own. The maps are followed for a target
machine by scaling them: ``compressor_scale`` takes a
:class:`~tmhp.compressor_efficiency.CompressorMapScale` with level factors for
the three quantities (``k_v``, ``k_ov``, ``k_f``) and shape factors that move
and stretch the ``eta_ov`` map about its peak (``delta_N``, ``w_N``,
``delta_r``, ``w_r``); ``model.plot_compressor_map()`` draws the scaled map
against the default.

To fit the scale to a product's catalogue, see
:doc:`/tutorials/calibrate-compressor`.

Source-side mechanics
=====================

ASHPB models its outdoor coil as a variable-speed fan coupled to an
ε-NTU heat exchanger. Its conductance at the rated airflow is
``UA_ou_rated = hp_capacity / LMTD_ou_rated``, from the coil's
rating-point LMTD (``LMTD_ou_rated``, 6.5 K by default). Fan electrical power follows the single-zone VAV
part-load curve of PNNL-26917 (PRM Reference Manual, Table 50): a cubic in
the ratio of the airflow to the rated airflow, with an electrical floor of
10 % of the rated fan power. The coil's ``UA`` follows the airflow
(``UA_ou_rated · (dV_ou_a / dV_fan_a_ref) ** n_ou``, ``n_ou`` 0.65), and its
ε follows from that ``UA``
and the heat capacity rate of the airflow the operating-point search chooses.
The rated fan power ``E_fan_rated`` is the rated flow times ``dP_fan_rated``
over ``eta_fan_rated`` (60 Pa and 0.6), or a catalogue fan power given as
``E_fan_rated`` itself (the two ways together are refused). At the rated flow
the default curve draws 0.998 of it.

The coil exchanges heat with the mass of air the fan moves:
``dV_ou_a`` is a volume at the outdoor temperature ``T0``, and the air mass
flow is ``air_density(T0) * dV_ou_a`` with the density of dry air at one
standard atmosphere (:func:`tmhp.air_properties.air_density`; 1.42 kg/m³ at
−25 °C, 1.26 at 7 °C, 1.15 at 35 °C). ``NTU_ou [-]``, the outlet temperature
``T_ou_a_out`` (fan heat included) and the air exergy flows use that one mass
flow, so ``c_a * rho(T0) * dV_ou_a * (T_ou_a_out - T0) = E_ou_fan - Q_ref_ou``
within a row. Against standard air at 15 °C (1.225 kg/m³) the COP at
nameplate capacity is 0.2 % higher at A7/W35 and 0.2 to 0.7 % higher at −7 °C;
from 25 to 45 °C outdoors it is typically 0.2 to 0.5 % lower. See :ref:`ashp-air-density` for what is left on
the volume flow and what is left out.

.. _ashpb-wet-outdoor-coil:

Wet outdoor coil
----------------

The outdoor coil runs below the outdoor air, and at most outdoor states below
its dew point (or frost point): it takes water out of the air as well as heat.
By default (``outdoor_wet_coil=True``) the coil is the wet coil of
:doc:`ashp` (:ref:`ashp-wet-coil`), the apparatus-dew-point / bypass-factor
coil at Lewis number 1: its driving difference is the dry-bulb difference
``T0 − T_e`` plus ``(h_fg / c_a) · max(0, w_in − w_sat(T_e))``, the duty
``Q_ref_ou [W]`` is ``Q_ou_sensible [W] + Q_ou_latent [W]``, and the air leaves
no wetter than saturated. The latent heat lets the coil carry its duty at a
warmer evaporating temperature or a smaller airflow. ``outdoor_wet_coil=False``
solves the coil dry; the humidity keys then report the humidity with no water
taken out.

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   model = AirSourceHeatPumpBoiler()                         # wet outdoor coil
   dry = AirSourceHeatPumpBoiler(outdoor_wet_coil=False)     # the dry coil
   row = model.analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.84)
   row["Q_ou_latent [W]"], row["m_dot_ou_condensate [kg/s]"], row["w_ou_a_out [kg/kg]"]

The outdoor humidity is the frost model's: ``RH_out`` of the call (or of the
step: ``RH_out_schedule``, the ``"RH_out"`` input of ``step``), else the
default of the :class:`tmhp.DefrostModel` (``DefrostModel(RH_out=...)``), else
84 % (``tmhp.defrost.RH_OUT_DEFAULT``, the EN 14511 rating humidity; also with
``defrost=False``). Below 0 °C it is relative to saturation over ice. The
coil and the frost correction see the same air.

The default 15 kW unit, 6 kW to a 45 °C tank at 2 °C and 84 %, with frost and
defrost. At this load both coils run at the smallest approach the superheat
admits (:ref:`fixed-superheat`), so the latent heat saves outdoor air and does
not raise the evaporating temperature. The multipliers of the two are the same,
0.826 for the capacity and 0.901 for the power:

.. list-table::
    :header-rows: 1
    :widths: 40 30 30

    * - Outdoor coil
      - dry coil
      - wet coil (default)
    * - ``T_ref_evap_sat [°C]``
      - −3.50
      - −3.50
    * - ``dV_ou_a [m3/s]``
      - 0.839
      - 0.547
    * - ``E_ou_fan [W]``
      - 44.0
      - 15.1
    * - ``E_tot [W]``
      - 2,211
      - 2,182
    * - ``cop_sys [-]``
      - 2.713
      - 2.749
    * - ``Q_ou_sensible`` / ``Q_ou_latent [W]``
      - 4,414 / 0
      - 3,074 / 1,341
    * - ``w_ou_a_in`` → ``w_ou_a_out [g/kg]``
      - 3.68 → 3.68
      - 3.68 → 3.00

What the coil assumes, beyond the indoor wet coil's assumptions:

- **Frost is taken out, not carried.** Below the triple point of water
  (0.01 °C) the vapour deposits as frost and :math:`h_{fg}` is the latent heat
  of sublimation, the heat of vaporisation at the triple point plus the heat
  of fusion, 333.55 kJ/kg: 2 834 kJ/kg
  (:func:`tmhp.heat_exchanger.surface_latent_heat`). The frost layer itself --
  its growth, its resistance, the defrost that melts it -- is not in the coil
  equation; that is the frost correction's (above), which multiplies the
  frost-free cycle of the wet coil as it multiplied that of the dry one, at
  that cycle's evaporating temperature.
  ``m_dot_ou_condensate [kg/s]`` is the water the frost-free coil takes out,
  scaled like every rate.
- **The surface is at the evaporating temperature.** A real fin surface is
  warmer by the fin, tube and refrigerant-side resistance (and, frosted, by the
  frost), so it starts to take water out at somewhat more humid air and takes
  out less. The latent heat here is an upper bound of that of the same
  ``UA``.
- **No double counting with the frost correction.** The EnergyPlus multipliers
  describe what frost growth and defrost cost a coil relative to its own
  frost-free performance; the wet coil changes that frost-free performance.
  The check against ten catalogue units is in :mod:`tmhp.defrost`.
- **Rating and defaults.** The reference state and the default
  ``LMTD_ou_rated`` (6.5 K) are those of the dry coil; the conductance it
  gives, ``UA_ou_rated = hp_capacity / LMTD_ou_rated``, is the same wet and
  dry.
- **Exergy.** The outdoor-air exergy flows are those of a dry air stream; the
  refrigerant side of the coil carries the latent heat and the air side only
  the temperature change, so ``Xc_ou_hx [W]`` of a wet row overstates the
  coil's destruction.

Sink-side mechanics
===================

.. _ashpb-tank-hx:

Tank heat exchanger
-------------------

The condenser is an external plate heat exchanger. Water drawn from the tank
passes through the plate and returns to the tank.
``T_tank_w`` is the temperature of the water entering the plate; the
refrigerant condenses above it by ``dT_ref_tank [K]``, the heat the cycle
condenses over the plate's conductance at the call's circulation flow. That
heat is the frost-free cycle's, ``Q_ref_tank_frost_free [W]``, which is
``Q_ref_tank`` where nothing frosts; the conductance is ``K_tank_hx`` at
``m_dot_w_rated`` and is recomputed for a call that gives ``m_dot_w``. The
default unit delivering 8 kW to a 45 °C tank at 2 °C and 84 % outdoor air
condenses 9,733 W, 4.55 K above the tank water over 2,140 W/K (8 kW alone
would give 3.74 K); with ``m_dot_w=0.2`` kg/s it condenses 9,733 W over
828 W/K, 11.76 K above.

.. list-table::
    :header-rows: 1
    :widths: 22 34 44

    * - Argument
      - Default
      - Rule
    * - ``m_dot_w_rated``
      - ``hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated`` 5 K
      - Circulation flow through the plate [kg/s], ``c_w`` 4,186 J/(kg·K):
        0.717 kg/s for the 15 kW default. ``analyze_steady(...,
        m_dot_w=...)`` solves one call at another flow. ``0`` selects a coil
        without circulating water, working against the tank temperature,
        whose ``LMTD_tank_hx_rated`` you give.
    * - ``LMTD_tank_hx_rated``
      - 4.0 K
      - Rating-point LMTD of the plate condenser at the rated circulation
        flow, where it carries the nameplate. Its conductance is
        ``UA_tank_hx = hp_capacity / LMTD_tank_hx_rated``, 3,750 W/K for the
        15 kW default. A smaller LMTD is a larger plate.
    * - ``K_tank_hx`` (property)
      - ``C_w (1 − exp(−UA_tank_hx / C_w))``, ``C_w = m_dot_w_rated · c_w``
      - Heat the plate carries per kelvin of condensing temperature above
        the entering tank water [W/K]; ``UA_tank_hx`` itself without
        circulating water. 2,140 W/K for the 15 kW default, so its nameplate
        duty condenses 7.01 K above the tank water.

The pump that circulates this water is not modelled: ``E_tot [W]`` is
``E_cmp + E_ou_fan`` (plus ``E_uv`` with a UV lamp, see
:doc:`/concepts/shared/subsystems`), and no pump heat
reaches the water.

Tank
----

ASHPB and all its variants use a single, fully mixed DHW tank.
``ASHPB_STC_tank`` pumps water through the collector and returns it to
the same tank. ASHPB has no ``tank_model`` argument. The multi-node
options belong to :doc:`gshpb` without subsystems.

By default the tank stays full: mains water replaces each litre drawn.
With ``tank_always_full=False`` the level varies instead. The draw lowers
it, and a make-up valve opens when the level reaches
``tank_level_lower_bound`` (0.5) and admits ``dV_tank_w_in_refill``
(1 L/s) until the level is back at ``tank_level_upper_bound`` (1.0). The
valve is followed inside each step, so a step can refill part of its
length. ``prevent_simultaneous_flow=True`` acts on a tank kept full
instead: a step that draws takes no make-up, and a step without a draw
refills at ``dV_tank_w_in_refill`` until the tank is full, so the level
varies; with ``tank_always_full=False`` it changes nothing. A draw that would replace the whole tank in less than 10 s
(``tmhp._validation.DHW_TANK_TURNOVER_MIN_S``: 15 L/s for the 151 L default
tank) is refused as a unit slip -- the schedule is in m³/s, and a value in
L/s or L/min lands far above it; the same check applies to GSHPB, WSHPB and
``step()``. Either way the step balances the water and its energy
together,

.. math::

   C_\mathrm{full}\,(L_1 T_1 - L_0 T_0) = \Delta t\,\bigl(Q + \rho c\,(\dot V_\mathrm{in} T_\mathrm{in} - \dot V_\mathrm{out} T_1) - UA\,(T_1 - T_\mathrm{sur})\bigr),
   \qquad L_1 = L_0 + (\dot V_\mathrm{in} - \dot V_\mathrm{out})\,\Delta t / V,

with the draw at the end-of-step temperature. The envelope loss
``UA_tank_wall`` does not depend on the level. The tank never drains
below ``TANK_LEVEL_MIN`` (0.1 % of its volume): a draw beyond what it
holds plus its make-up is cut, and the cut is reported as
``dV_mix_w_out_unmet [m3/s]``. A run of a level-varying tank starts with
``tank_level_init`` of at least ``TANK_LEVEL_MIN``.

Every step reports the hot-water service: ``Q_dhw_request [W]`` is the
scheduled draw at the set point ``T_mix_w_out`` counted from the mains
temperature, ``Q_dhw_unmet [W]`` the part not delivered — the tank was
colder than the set point, so the water arrived cold, or a level-varying
tank cut the draw. ``analyze_dynamic`` warns once
(``tmhp.dhw.DHWUnmetWarning``) when a run leaves demand unmet; see
:ref:`hot-water-service` for the run totals.

A step on which the thermostat called but the compressor could not run (an
off row with a ``failure_reason``), or ran below the nameplate duty
(``capacity_clamped == "max"``), is not reported while the run goes on.
``analyze_dynamic`` ends with one ``tmhp.OperatingLimitWarning`` that counts
such steps by limit and says what they did to the tank, and the same totals
are in ``df.attrs["operating_limits"]``; ``analyze_steady`` warns once about a
point that does not run or runs reduced (:ref:`operating-limit-warning`).

Composed variants
=================

For a day run through an ASHPB with PV and a battery, and the keys the
variants add to the results, see :doc:`/models/solar-and-battery`; for the
collector in the mains line, see :doc:`/tutorials/solar-preheat`.

.. tab-set::
   :class: composition-tabs

   .. tab-item:: Base

      The standalone ASHPB: outdoor coil ε-NTU evaporator, R32 cycle,
      DHW tank charge.

      .. code-block:: python

         from tmhp import AirSourceHeatPumpBoiler

         ashpb = AirSourceHeatPumpBoiler(ref="R32")
         result = ashpb.analyze_steady(
             T_tank_w=55.0,
             T0=7.0,
             Q_ref_tank=8_000,
         )

   .. tab-item:: + STC preheat

      Adds a flat-plate STC that preheats mains water entering the
      tank. Reduces the tank-charge duty the heat pump has to deliver.

      .. code-block:: python

         from tmhp import ASHPB_STC_preheat
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = ASHPB_STC_preheat(stc=stc, ref="R32")

   .. tab-item:: + STC tank loop

      A pumped collector loop draws tank water, heats it and returns it,
      under a differential controller with a storage high limit
      (``T_stc_tank_max``, 85 °C).

      .. code-block:: python

         from tmhp import ASHPB_STC_tank
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = ASHPB_STC_tank(stc=stc, ref="R32")

   .. tab-item:: + PV / ESS

      Photovoltaic generation + ESS preferentially feeds the
      compressor and auxiliaries.

      .. code-block:: python

         from tmhp import ASHPB_PV_ESS
         from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem

         model = ASHPB_PV_ESS(
             pv=PhotovoltaicSystem(),
             ess=EnergyStorageSystem(),
             ref="R32",
         )

The collector and its loops, the PV and battery balances and the UV lamp are
described in :doc:`/concepts/shared/subsystems`.

Validation
==========

ASHPB and ASHP are compared with manufacturer catalogues in one parity
harness: of the 17 units, 15 are scored (the Samsung EHS Mono HT Quiet R32
14 kW unit is one of them). See :doc:`/validation/index` for the parity
plot, the per-unit results and the catalogues shown but not scored.
