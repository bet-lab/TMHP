====================================
Air-source heat pump boiler (ASHPB)
====================================

.. |ashpb| raw:: html

   <span class="glossary" data-term="ashpb">ASHPB</span>

Use an air-source boiler to heat a domestic hot-water tank. This is the
model used in the :doc:`quick start </getting-started/quickstart>`.

.. container:: model-navigation

   `Overview`_
   `Base usage`_
   `Physics <Source-side mechanics_>`__
   `API reference`_
   :doc:`Result keys </concepts/result-keys>`

Overview
========

|ashpb| solves the closed refrigerant cycle every step against an
outdoor coil (ε-NTU air-side) and a tank-coupled condenser. The
class is :class:`tmhp.AirSourceHeatPumpBoiler`. Three composed
variants extend it with subsystems:

- :class:`tmhp.ASHPB_STC_preheat` — STC heats the mains feed before it
  reaches the tank.
- :class:`tmhp.ASHPB_STC_tank` — a pumped collector loop charges the
  tank, with a storage high limit.
- :class:`tmhp.ASHPB_PV_ESS` — PV generation + battery storage routes
  electricity to the compressor and auxiliaries before drawing grid.

.. figure:: ../_static/system_schematic.png
    :alt: Reference ASHPB instantiation with outdoor unit,
        refrigerant loop, hot-water tank, and mixing valve.
    :align: center
    :width: 100%

    Reference ASHPB instantiation. This physical wiring view is useful
    for the validated air-source DHW case, while the shared compressor /
    expander / heat-exchanger cycle core is reused by the other TMHP
    source and demand-side families.

Base usage
==========

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   ashpb = AirSourceHeatPumpBoiler(ref="R32")

   # Steady-state snapshot
   result = ashpb.analyze_steady(
       T_tank_w=55.0,    # tank water [°C]
       T0=7.0,           # outdoor air [°C]
       Q_ref_tank=8_000, # target condenser duty [W]
   )

   print(result["cop_sys [-]"])

For the R32 thermostat warning, see the :doc:`quick start </getting-started/quickstart>`.
To simulate a changing demand, follow the :doc:`24-hour example </getting-started/first-dynamic-simulation>`.

In a dynamic run the compressor cycles between ``T_tank_w_lower_bound``
and ``T_tank_w_upper_bound`` (60 / 65 °C). The thermostat is followed
inside each step, so a step reports the fraction of it the compressor ran
(``runtime_fraction [-]``), its starts (``hp_starts [-]``) and heat and
power averaged over the step; ``min_on_time_s`` / ``min_off_time_s``
(default 0) hold the compressor to a minimum run and rest time. See
:ref:`time-step-and-thermostat`.

The upper set point has to lie inside the compressor envelope of the
refrigerant: the cycle condenses at the tank temperature plus the condenser
approach, and the envelope ends at ``T_cond_max`` (R134a 80 °C, R290 75 °C;
R410A, R32 and R407C 65 °C, which reach about 60 °C in the tank; see
:doc:`/developer/reference-operating-limits`). A band above that is capped at
construction with a ``UserWarning`` -- the default 60–65 °C becomes
55–60 °C with R32 or R410A -- and the thermostat stops the heat pump at the
cap. ``analyze_steady`` against a hotter tank returns a reduced duty
(``capacity_binding == "condensing_temperature"``) or the off state with
``failure_reason == "condensing_temp_above_max"``.

That cap is the *envelope stop* (``T_cond_max − hp_capacity / K_tank_hx`` at
the condensing-limit pressure), and the in-step thermostat stops the
compressor there whatever ``min_on_time_s`` says, as in :doc:`gshpb` and
:doc:`wshpb`: a protection stop outranks the minimum run time. The step is a
normal one (``failure_reason == "none"``) with ``hp_stop_reason ==
"condensing_limit"``; ``hp_stop_reason`` is on every dynamic row and ``None``
elsewhere. Before, a minimum run time carried the tank past the stop by an
amount that depended on the step, and the run ended in a
``condensing_temp_above_max`` step: R32 with ``min_on_time_s=1800`` peaked at
62.6 °C with 60 s steps and at 65.1 °C with 600 s steps (1.51 against
1.95 kWh of heat in 2 h); it now stops at 60.0 °C with both (1.055 kWh).
Runs without a minimum run time are unchanged. ``ASHPB_PV_ESS``,
``ASHPB_STC_preheat`` and ``ASHPB_STC_tank`` inherit the step and behave the
same (a collector may still heat the tank beyond the stop, up to its own
storage limit).

.. _ashpb-reduced-duty-charging:

Charging past the cut-out at reduced duty
-----------------------------------------

Stopping where the *nameplate* duty meets the condensing limit is the
behaviour of a fixed-speed unit, or of one whose controller ends the charge on
its high-pressure protection. An inverter unit slows its compressor there and
keeps charging, which is what ``analyze_steady`` reports against a hotter tank.
``condensing_limit_control`` chooses between the two:

(The figures of this section are those of the dry outdoor coil,
``outdoor_wet_coil=False``. With the default wet coil
(:ref:`ashpb-wet-outdoor-coil`) at 84 % outdoor humidity the stretch ends up to
0.2 K lower: 63.63 / 62.62 / 61.09 °C at −7 / 15 / 35 °C outdoor.)

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - value
     - a dynamic run
   * - ``"stop"`` (default)
     - ends the charge at the envelope stop above; the set points are capped
       there. Results are those of every release so far.
   * - ``"reduce_duty"``
     - runs on past the envelope stop at the largest duty inside the limit,
       ``K_tank_hx (T_reach − T)`` (``T_reach``: ``T_cond_max`` as the cycle's
       bubble point), down to the smallest duty the compressor runs at
       continuously. The set points are capped where that duty meets the
       limit, ``T_reach − Q_min / K_tank_hx``.

Past the envelope stop the tank approaches ``T_reach`` as a first-order lag
with the time constant ``C_tank / K_tank_hx`` (295 s for the default tank and
a 15 kW unit), far shorter than an hourly step. The in-step thermostat follows
it in closed form, so the charge below comes out the same at any step; see
:ref:`the operating-limits reference <reduced-duty-charging>` for the method,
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

   * -
     - ``"stop"``
     - ``"reduce_duty"``
   * - thermostat band
     - 55.99–57.99 °C (capped, warning)
     - 60–62 °C (as asked)
   * - highest tank temperature of the hour (where the charge ends; 60 s
       steps)
     - 57.99 °C
     - 62.00 °C
   * - tank at the end of the hour (the tank cools after the charge)
     - 57.77 °C
     - 61.77 °C
   * - compressor run time
     - 337 s
     - 589 s (252 s on the limit)
   * - heat / electricity
     - 1.405 / 0.449 kWh (COP 3.13)
     - 2.111 / 0.693 kWh (COP 3.05)

With 60 s, 600 s and 3600 s steps the ``"reduce_duty"`` run ends the hour
within 0.006 K, 0.005 % of heat and 0.11 % of electricity of one another. That is
this tank (loss coefficient 1.15 W/K) and this limit. A tank that loses heat
fast depends on the step with either option, because a step's tank
temperature is one implicit solve with the loss at its end: 0.02 K and 0.02 %
of heat at 4.6 W/K, 0.2 K and 1.8 % at 76.65 W/K, against a fine-step
reference (0.1 K and 0.3 % with ``"stop"``).

The smallest continuous duty depends on the outdoor air: warmer air gives the
compressor denser suction gas, so more duty at its lowest speed, and the limit
is met at a colder tank (63.1 °C at 7 °C outdoor, 61.3 °C at 35 °C for the
machine above). The thermostat's cap is evaluated once, at the outdoor
temperature of the rating point (``charge_limit_reference_C``); each step
applies the stop of its own outdoor state, and where that lies below the set
point the compressor stops there (``hp_stop_reason == "condensing_limit"``;
``"boiling_limit"`` where the stop that acted was 100 °C, which a refrigerant
with a limit above about 101 °C reaches first). While the call stands it then
holds the tank at the stop -- a mean of on/off cycling reported as one run:
one start, ``runtime_fraction [-]`` the share of the time it is on, and a
carried state that says "running" since that start -- or, with a minimum rest
time (``min_off_time_s``), rests for that time and restarts, each restart a
counted start. A tank that is above the stop of its step (warmer air has
lowered the stop, or the run starts there) cools to it first and is held from
then on, as one start (the R32 unit with set points of 62–65 °C, from 61.8 °C
at 35 °C outdoor: the stop is 61.30 °C, and the run has one start with 60 s,
600 s and 3600 s steps). With a frosting coil the limit binds the frost-free cycle and
the heat delivered is its mean over frosting and defrost.

All of this covers the outdoor states in which the condensing limit is the
limit that governs the stretch from the envelope stop to the charging limit.
Each outdoor state is checked for it once, with three cycles: at the envelope
stop, at the middle of the stretch and at its end, each asked for the duty
the condensing limit leaves there. If one of them does not run, delivers
another duty (by more than 0.1 %) or names another limit, reduced-duty
charging is **withheld** in that outdoor state: the step is solved exactly as
``"stop"`` solves it, ending the charge at the envelope stop, with
``reduced_duty_fraction [-]`` 0 and ``reduced_duty_withheld`` naming what
withheld it on the rows in which the envelope stop acted. The thermostat band
is not capped again, so the call above the envelope stop stands. The three
cycles are a sample of the stretch. Each step that charges on the limit also
checks its own cycles the same way, at the mean of its own stretch, and is
withheld alone if one fails (``reduced_duty_withheld == "cycle"``, a value
that names no limit and is written in other situations too; the reference
lists them). So the
verdict of an outdoor state does not depend on the step, but where another
limit acts only between the three sampled tank temperatures, which steps are
withheld does: the charge then depends on the step size (the
:ref:`reference <reduced-duty-charging>` has a constructed case: 4.8 % of
the heat between 60 s and 600 s steps). None of the default machines'
charges measured does this. Cold air does
this through the pressure-ratio ceiling, which then leaves less than the
nameplate duty at the envelope stop (``"pressure_ratio"``, and
``"outdoor_coil"`` in the degree above it, where the coil at its largest
airflow is what holds the cycle: the 15 kW R290 unit at −13 °C and below, the
R32 unit at −14 °C and below; they qualify from −12 °C and −13 °C up),
through a low discharge-temperature limit (``"discharge_temperature"``), and
through the compressor's speed ceiling (``"compressor"``) where that is lower
than the default 120 rev/s, which the envelope stop does not need down to
those temperatures (the R290 unit with ``rps_max=100``: −5 °C and below).
R32, 15 kW, −15 °C outdoor, set points 60–62 °C, one hour from 57.5 °C:
57.99 °C, 0.1296 kWh of heat and 0.0816 kWh of electricity with 60 s, 600 s
and 3600 s steps alike, the rows of ``"stop"`` with
``reduced_duty_withheld == "pressure_ratio"`` (the
:ref:`reference <reduced-duty-charging>` has the rule, the table of source
states and the other cases).

``analyze_steady`` is not changed by the option. For this family it keeps
returning a running point for up to a kelvin above the charging limit (to
63.3 °C at 7 °C outdoor, 62.2 °C at 35 °C): its duty search finds
states at the speed floor that deliver less than the minimum-speed duty by
widening the outdoor coil's approach. The dynamic run does not use those; its
floor is the minimum-speed duty ``analyze_steady`` itself reports as
``Q_min [W]``.

**Which control each option stands for, and the default** (#227). The two
options are two kinds of control found in manufacturers' manuals:

- ``"reduce_duty"`` is an inverter compressor's high-pressure limiting. Above
  a set condensing pressure the controller lowers the compressor's frequency
  limit in steps and releases it when the pressure falls (Daikin ERQ service
  manual: above 3.04 MPa; Mitsubishi City Multi: the frequency is lowered
  every 30 s while the high pressure is above its limit). The option follows
  that as a continuous duty. It starts where the nameplate duty condenses on
  ``T_cond_max`` (57.99 °C for the R32 unit above, whatever the outdoor
  air), lowers the duty by ``K_tank_hx`` (2.14 kW) per kelvin of tank, and
  ends where the duty at the compressor's speed floor condenses on the limit
  (63.63 / 62.64 / 61.30 °C at −7 / 15 / 35 °C outdoor) or at the set point.
- ``"stop"`` is a fixed-speed unit, which its high-pressure switch stops, or
  a domestic-hot-water controller whose highest heat-pump tank temperature
  (the "HP MAX" setting of Daikin Altherma controllers, for one) is the
  nameplate cut-out.
- Real units heat a tank above the heat pump's reach with an electric
  booster heater. The boilers have none, so a set point above the end of the
  charge is capped (with a warning), and the heat a booster would add is not
  in the results.

The start and the end are kept as they are (co-author decision on #227,
2026-11-22). The start is the protection limit itself: no data was found on
the margin between the pressure at which a controller starts limiting and the
pressure of its high-pressure switch. The end is the duty at the speed floor;
it is to be checked against the manufacturers' published envelopes (the
highest leaving water temperature by outdoor temperature).

The default stays ``"stop"``. It changes to ``"reduce_duty"`` once all of
these hold:

1. The withheld outdoor states no longer break the charge, or the annual
   effect of the break has been measured and accepted. The break: the 15 kW
   R290 unit with set points of 70–72 °C, one hour from 60 °C, reaches
   72.00 °C with 2.114 kWh at −12 °C but stops at 67.99 °C with 1.456 kWh at
   −13 °C (``reduced_duty_withheld == "outdoor_coil"``).
2. The cost of a year with hourly outdoor states is acceptable. A week of
   hourly steps of the R32 unit (set points 60–62 °C) takes 17.6 s against
   2.7 s with ``"stop"``.
3. The per-refrigerant limits of #229 are settled; they move the start and
   the end.
4. ``GroundSourceHeatPumpBoiler`` with a stratified or hybrid tank, which
   refuses ``"reduce_duty"``, gets a default that depends on the tank model.

Figures of the R32 example (the hour, the two cycles on a T-h diagram, and
the start and end by outdoor temperature) are in
``validation/reduced_duty_charge/``.

Steady state below the minimum capacity
=======================================

A request below what the compressor delivers at ``rps_min`` is met by
switching it on and off, and ``analyze_steady`` reports that point
(``capacity_clamped == "min"``) as the mean over the cycling period — the
convention of :doc:`ashp`, with the EN 14825 form for a unit delivering to
water (:ref:`boiler-steady-cycling` has the formula and a table):

- ``Q_ref_tank [W]`` equals the request and ``PLR_delivered [-]`` follows it;
  ``Q_min [W]`` is the duty of the running machine and ``capacity_ratio [-]``
  the request divided by it.
- ``runtime_fraction [-]`` equals the capacity ratio. Heat and flow rates
  (``Q_ref_tank``, ``Q_ref_ou``, ``Q_ou_a``, ``m_dot_ref``, ``dV_ou_a``) are
  the running values times it, as in a dynamic step.
- ``E_cmp``, ``E_ou_fan`` and ``E_tot`` are the running values times
  ``CR + (1 − Cc)(1 − CR)``: the unit keeps drawing ``1 − Cc`` of its running
  input while the compressor is off. Both COPs are the continuous ones times
  ``part_load_factor [-]``; ``E_cycling_loss [W]`` is the off-state part.
- Temperatures, pressures and speed are those of the running machine.

On the speed floor the outdoor fan still has a range to choose from, and each
airflow is a machine that delivers a different heat, all above the request.
The running machine of the row is the most efficient of them (the least
``E_tot`` per unit of heat delivered), at any tank temperature. A tank within
0.5 K of ``T_tank_w_upper_bound``, or above it, used to be ranked on total
power instead, which at the floor is nearly flat in the outdoor approach and
returned a starved coil. R290 at 45 °C air against a 65 °C tank: the least
total power on the floor is at 22 K of outdoor approach with the fan at its
lowest flow, a running-machine COP of 3.83 where the floor offers 5.26 at
7.7 K (on the default compressor maps, ``ossorio-r290-te-2026-11-21``; with
the compressor defaults when the ranking was replaced, 16 K, 4.27 and 5.29).

The minimum speed is not always the lower end of continuous operation. At a
large lift the compressor efficiency falls towards low speed, and the
compressor envelope (:doc:`../developer/reference-operating-limits`) can
refuse the point before ``rps_min`` is reached, for the discharge
temperature, which the falling efficiency drives above ``T_dis_max`` even
with the discharge-temperature control used up. The default 15 kW unit with
R32 at −20 °C outdoors against a 60 °C tank runs down to about 2.2 kW
(16 rev/s, suction quality 0.9 at the 150 °C limit) and no further. At −15 °C
against 60 °C, and with R290 at −7 °C against 55 or 65 °C, R134a at −7 °C
against 55 °C and R410A at −15 °C against 55 °C, it reaches its minimum speed
first (2.4 to 2.9 kW). A request below that duty was answered
with the unit switched off (``failure_reason == "discharge_temp_above_max"``)
while a larger one ran. It is met the same way as one below the minimum speed,
and as :doc:`ashp` does: the unit cycles at the smallest duty the envelope
admits. The row has ``capacity_clamped == "min"``, ``Q_min [W]`` is that duty
(found by bisection on the duty, to 0.5 %; the same for every request below
it), and the compressor speed of the row is above ``rps_min``. The mean
carries the EN 14825 degradation like any other cycling row
(``runtime_fraction [-]``, ``E_cycling_loss [W]``), so its COP is never above
that of the continuous point it cycles at. With ``Cd_cycling=None`` the row is
that continuous point, which delivers more than the request.

The smallest duty is used, not a more efficient larger one: the request just
above it is met in continuous operation there, so the result has no step at
the boundary, and a unit that cycles runs as long as its protections let it.
Where that duty is a large share of the nameplate the unit is off for most of
the time at small loads (2.1 kW, 14 % of the nameplate, in the R32 case
above); ``runtime_fraction [-]`` says how much.

The reason remains where no duty runs at all: the limits that refuse the duty
from above (the pressure ratio, the outdoor coil, the condensing temperature,
the discharge temperature itself at a larger lift) meet the one from below.
The default 15 kW unit with R32 against a 55 °C tank is such a case at −25 °C
outdoors: the discharge limit refuses the smallest duties and the
pressure-ratio ceiling every larger one, so there is no duty to cycle at (at
−24 °C it still runs, at up to 2.9 kW, held by the pressure ratio). A dynamic
step is not affected: its thermostat runs the compressor at the nameplate
duty.

``Cd_cycling`` is the coefficient ``Cc``: 0.9 by default (the standard's value
for an untested unit), ``1 − P_off / P_on`` for a unit with a measured standby
power, ``1.0`` for loss-free cycling, and ``None`` for the continuous
minimum-speed point, which delivers more than the request. An 8 kW R32 unit
at 7 °C air and a 35 °C tank delivers 1.9 kW at its minimum speed: a 400 W
request now returns 400 W at 154 W (system COP 2.59 against 3.55 for the
running machine). Before the cycling model it returned the minimum-speed duty
itself (with the defaults of then 3.7 kW at 822 W of input).

.. note::

   The declared COP of an EN 14825 part-load condition belongs to the
   declared capacity at that condition — the unit running at its lowest step
   when the load is below it — and the standard applies the degradation
   afterwards, in the bin calculation. Compare a certified part-load COP with
   the running machine: build the model with ``Cd_cycling=None``, or divide
   ``cop_sys [-]`` by ``part_load_factor [-]``.

A dynamic run is not affected: the tank thermostat already switches the
compressor, which runs at ``hp_capacity`` for ``runtime_fraction [-]`` of a
step.

.. _ashpb-frost:

Frost and defrost
=================

Below 5 °C outdoor the coil frosts and the unit stops heating from time to
time to melt it; a catalogue figure at A2 or A−7 is the mean over both. The
boiler applies the adjustment :doc:`ashp` applies (:mod:`tmhp.defrost`: the
EnergyPlus DX heating-coil model with on-demand reverse-cycle defrost, its
constants unchanged, switched on at and below 5 °C), on by default, in
``analyze_steady`` and in the cycle of every dynamic step. The coil
temperature of the correction is the evaporating temperature of the
operating point (#280; :ref:`the coil temperature <ashp-frost-coil>`):

- The operating-point search evaluates the correction for every outdoor
  approach it tries, at that candidate's ``T_ref_evap_sat``. A request is met
  by the mean, so each candidate's frost-free cycle is solved at the larger
  duty ``(Q_ref_tank + Q_defrost) / frost_capacity_factor`` of its own frost,
  and the candidates are ranked by the mean: the input over frosting and
  defrost per unit of the heat that reaches the tank. A warmer coil frosts
  less and costs more outdoor-fan power; the search weighs the two. Nothing
  about the frost is fixed before the cycle is solved, and there is no loop
  between the two. ``T_frost_coil [°C]`` is the coil temperature the row was
  corrected at, its own ``T_ref_evap_sat [°C]``.
- ``Q_ref_tank [W]`` is the mean heat that reaches the tank: the request,
  unless the larger duty runs into the compressor's speed ceiling or the
  operating envelope (``capacity_clamped == "max"``); the ceiling is then
  that of the ceiling machine's own frost.
- ``E_cmp [W]`` is the frost-free compressor power times
  ``frost_power_factor + defrost_fraction`` (heating, then defrosting — the
  compressor is taken to draw the same power while it defrosts);
  ``E_defrost [W]`` is the defrosting part. ``E_ou_fan [W]`` is multiplied by
  ``frost_power_factor [-]``.
- ``Q_defrost [W]`` is the heat a reverse-cycle defrost takes back from the
  tank water. A unit cycling below its minimum capacity frosts at the
  evaporating temperature of the running floor machine and defrosts only
  while it runs, so that heat is ``runtime_fraction [-]`` of the continuous
  figure.
- Heat and flow rates (``Q_ref_ou``, ``Q_ou_a``, ``m_dot_ref``, ``dV_ou_a``)
  are scaled with the delivered heat; temperatures, pressures, speed and
  efficiencies are those of the frost-free cycle, whose duty and input are
  ``Q_ref_tank_frost_free [W]`` and ``E_tot_frost_free [W]``. ``Q_min [W]``
  of a cycling row is the frost-free duty at the minimum speed.
- In a dynamic step the thermostat asks for ``hp_capacity`` and the running
  cycle is that mean, searched the same way; ``E_defrost [W]`` and
  ``Q_defrost [W]`` are step averages like the other rates. The stretch a
  ``condensing_limit_control="reduce_duty"`` step charges on the condensing
  limit is a straight line in the tank temperature only with one frost
  state, so the line takes the frost of the cycle where it begins (the
  nameplate duty on the condensing limit); the stretch's own cycles are
  solved with their own frost.

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler
   from tmhp.defrost import DefrostModel

   AirSourceHeatPumpBoiler()                                   # frost and defrost, 84 % RH
   AirSourceHeatPumpBoiler(defrost=False)                      # the frost-free steady state
   AirSourceHeatPumpBoiler(defrost=DefrostModel(RH_out=0.70))  # another default humidity
   AirSourceHeatPumpBoiler(defrost=DefrostModel(coil_temperature="correlation"))  # EnergyPlus' coil
   AirSourceHeatPumpBoiler(defrost=DefrostModel(frost_point_band_K=3.0))  # no fixed losses in dry air

   # Humidity per call, per step, or as a schedule (fraction, 0-1):
   # model.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=8000.0, RH_out=0.9)
   # model.analyze_dynamic(..., RH_out_schedule=rh)      # one value per step
   # model.step(state, {..., "RH_out": 0.9}, dt_s)

The default 15 kW unit delivering 8 kW to a 45 °C tank at 84 % relative
humidity (``defrost=False`` is the frost-free cycle; all with the wet outdoor
coil, :ref:`ashpb-wet-outdoor-coil`):

.. list-table:: The default 15 kW unit delivering 8 kW to a 45 °C tank
    :header-rows: 1
    :widths: 30 12 12 12 12 12 12

    * - Outdoor air
      - 7 °C
      - 4 °C
      - 2 °C
      - 0 °C
      - −7 °C
      - −15 °C
    * - System COP, frost-free
      - 3.64
      - 3.40
      - 3.25
      - 3.10
      - 2.64
      - 2.23
    * - System COP, with frost and defrost
      - 3.64
      - 2.96
      - 2.84
      - 2.71
      - 2.35
      - 2.01
    * - System COP, ``coil_temperature="correlation"``
      - 3.64
      - 2.72
      - 2.64
      - 2.55
      - 2.28
      - 1.99
    * - ``defrost_fraction [-]``
      - 0
      - 0.037
      - 0.036
      - 0.034
      - 0.022
      - 0.011
    * - ``T_ref_evap_sat [°C]``, frost-free
      - 2.39
      - −0.52
      - −2.40
      - −4.29
      - −11.24
      - −19.07
    * - ``T_ref_evap_sat [°C]``, with frost (``T_frost_coil``)
      - 2.39
      - −0.35
      - −2.26
      - −4.19
      - −11.25
      - −19.18
    * - Coil of the correlation [°C]
      - —
      - −5.31
      - −6.95
      - −8.59
      - −14.33
      - −20.89

With frost the unit runs a frost-free duty of about 9.5 kW to deliver the
mean 8 kW, yet evaporates no colder than the frost-free 8 kW cycle near
freezing: the search buys a lighter frost with more outdoor air. The
correlation's coil is 3 to 5 K colder than the evaporating temperature
between 0 and 4 °C and collects much more frost there; at −15 °C the two are
within 2 K. At 4 kW the unit frosts less (2.92 at 2 °C, evaporating at
−1.14 °C, against 3.26 frost-free): the fixed losses of the frosted coil
(12.5 % of the capacity, 4.6 % of the power) apply at every load, and only
the deposition follows the coil. Frost also lowers what the unit can deliver:
at A2 against a 35 °C tank the default unit reaches its speed ceiling at a
frost-free 27.8 kW, a mean of 21.6 kW -- what a 25 kW request receives.

**Dry air.** The default keeps EnergyPlus' rule: the fixed losses apply in
any air below 5 °C, also air whose frost point is below the evaporating
temperature (:ref:`dry air <ashp-frost-dry>`). At −5 °C and 50 % relative
humidity the default 15 kW unit delivering 10 kW to a 40 °C tank draws
3,734 W, where the frost-free cycle draws 3,391 W; with a frost-point band
(``DefrostModel(frost_point_band_K=3.0)``, the default before #280) the air,
whose frost point is below the coil, is not corrected and the unit draws the
frost-free figure. At 60 % it draws 3,737 W against 3,391 W with the band,
and at the rating humidity, 84 %, 3,787 W either way.

.. note::

   The multipliers come from air-to-air DX coils and were fitted with
   EnergyPlus' coil-temperature correlation; evaluated at the evaporating
   temperature they are an extrapolation, not refitted (:doc:`ashp`,
   *Frost and defrost*). The condenser approach, the discharge temperature
   and the envelope checks are those of the frost-free cycle at the larger
   duty, not of a coil with frost on it. See
   :doc:`/concepts/scope-and-limits`.

Default compressor efficiencies
===============================

A bare ``AirSourceHeatPumpBoiler`` takes its compressor from the default maps
of :mod:`tmhp.compressor_efficiency` (coefficient set
``ossorio-r290-2026-11-30``): the volumetric efficiency ``eta_v`` sets the
mass flow, the overall efficiency ``eta_ov`` the electrical input
``E_cmp = m_dot (h_2s - h_1) / eta_ov``, and the heat-loss share ``f_loss``
the heat the shell gives off, ``Q_cmp_loss = f_loss E_cmp``; the discharge
enthalpy follows from the energy balance (#274). Every family takes the same
maps, whatever its refrigerant and compressor: they are fitted to 134
measured points of one 46 cm³/rev R290 scroll, not to heat-pump catalogues,
and are evaluated at the pressure ratio, the shaft speed in rev/s and the
evaporating saturation temperature. They are fitted on the power of
compressor and inverter together, so ``E_cmp [W]`` is the inverter input;
there is no separate drive model. The maps, their data and their limits are
described in :doc:`/validation/defaults` and in the coefficient archive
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
   +1.2 %: low where the coil frosts, high in warm, humid air). With R32 the default 15 kW unit runs at pressure
   ratios 8.3 and 10.9 at A−7/W65 and A−15/W65 and has an uncontrolled
   discharge of 172 and 196 °C there; the
   discharge-temperature control holds ``T_dis_max`` (150 °C) by lowering
   the suction superheat and then letting the suction go wet down to
   ``x_suction_min`` (by default 0.9 for every refrigerant for now), and a
   request it cannot hold runs at the largest
   smaller duty that it can (``capacity_clamped == "max"``), or is refused
   when there is none (see :doc:`/developer/reference-operating-limits`).

A model takes no efficiencies of its own. The maps are followed for a target
machine by scaling them: ``compressor_scale`` takes a
:class:`~tmhp.compressor_efficiency.CompressorMapScale` with level factors for
the three quantities (``k_v``, ``k_ov``, ``k_f``) and shape factors that move
and stretch the ``eta_ov`` map about its peak (``delta_N``, ``w_N``,
``delta_r``, ``w_r``); ``model.plot_compressor_map()`` draws the scaled map
against the default. The earlier default models -- the semi-empirical models
of 2026-11-15, the quadratic map of 2026-10-06 and the correlations before it
-- are no longer in the library; their archives are kept in
``validation/coefficients/`` (``README.md``).

.. _ashpb-compressor-calibration:

Calibrating the compressor to a catalogue
-----------------------------------------

:func:`tmhp.calibrate_compressor` finds the scale that makes a model follow a
product's published operating points (#189). Give it a function that builds
the model for a scale, and the catalogue as a table::

    import pandas as pd
    from tmhp import AirSourceHeatPumpBoiler, calibrate_compressor

    def make_model(scale):
        return AirSourceHeatPumpBoiler(ref="R32", hp_capacity=9000.0, V_cmp_ref=42e-6, compressor_scale=scale)

    table = pd.read_csv("catalogue.csv")  # outdoor air, leaving water, heating duty [W], COP
    cal = calibrate_compressor(make_model, table, columns={"T0": "air_C", "T_w_out": "water_C", "Q": "Q_W", "cop": "COP"})
    model = make_model(cal.scale)          # the calibrated machine
    print(cal.adopted_stage, cal.scale)
    cal.plot_parity(); cal.plot_stages(); cal.plot_map("eta_ov")

Each row is solved with ``analyze_steady`` at the EN 14511 water boundary --
the water enters the standard's rise below the leaving temperature, at the
flow that carries the published duty -- as the validation harness and the
EnergyPlus plugin do. ``table="duty"`` (the default) reads rows at a published
duty; ``table="max_capacity"`` reads a maximum-capacity table, whose rows the
model must reach at its ceiling. A published discharge temperature
(``T_dis``) and compressor speed (``rps``) are used when the table has them.

The factors are fitted in nested stages, each refitting all its free factors
and judged against the last adopted one:

.. list-table::
    :header-rows: 1
    :widths: 10 40 50

    * - Stage
      - Free factors
      - Free only when
    * - L0
      - ``k_ov`` (and ``k_v``)
      - ``k_v``: the table gives the speed, or is a maximum-capacity table
    * - L1
      - + ``k_f``
      - the table gives the discharge temperature (a heating COP sees
        ``eta_ov`` and ``f_loss`` together)
    * - M1, M2
      - + ``delta_N``, then + ``w_N``
      -
    * - M3
      - + ``delta_r``, ``w_r``
      -

A stage is adopted when its 5-fold cross-validated RMSE of
``ln(COP_model / COP_catalogue)`` drops by at least 10 % against the last
adopted stage, each new factor's 95 % interval excludes its identity, no two
free factors correlate beyond ``|rho| = 0.95``, and no new factor rests on its
search bound (:class:`~tmhp.compressor_calibration.AdoptionRule`). **The rule
is provisional** until the adoption rule of #272 is settled. The interval is
the linearised one at the optimum (Student t on the residual degrees of
freedom); read it as how flat the error valley is, not as a probability,
since a catalogue's residuals are mostly the model's systematic gap. A factor
the table cannot locate stays at its identity and is reported
``"unidentified"``; one fitted in a stage that was not adopted is reported
``"not_adopted"`` with its estimate. Rows the default model cannot solve (a
duty above its ceiling, a duty it meets only by cycling) are left out before
the fit and listed in ``cal.excluded``; a row a candidate cannot solve counts
with a fixed residual (:data:`~tmhp.compressor_calibration.FAIL_RESIDUAL`).
Diagnostics -- a discharge below the isentropic one with the shell loss it
implies, maps read outside their data -- are reported per row and never
reject a row or a candidate.

``cal.to_dict()`` is a JSON-safe record and
:meth:`~tmhp.compressor_calibration.CompressorCalibration.from_dict` reads it
back; a record fitted on other default maps (another
``COEFFICIENT_VERSION``) is refused, since the same factors on other maps
describe another machine. Limitation: ``k_ov`` and ``k_f`` move
independently, so the shell heat loss is not tied to the overall efficiency
(#275). The air-to-air models (:doc:`ashp`) have no catalogue adapter yet
(#193). The calibrated parity of the air-to-water catalogues is in
:ref:`validation-calibrated-parity`.

Source-side mechanics
=====================

ASHPB models its outdoor coil as a variable-speed fan coupled to an
ε-NTU heat exchanger. Fan electrical power follows an ASHRAE
90.1-style cubic-with-speed curve; coil ε is recomputed each step
from the resolved refrigerant mass flow. At the rated flow the fan draws
``E_fan_rated``: the flow times ``dP_fan_rated`` over ``eta_fan_rated``
(60 Pa and 0.6), or a catalogue fan power given as ``E_fan_rated`` itself
(the two ways together are refused).

The coil exchanges heat with the mass of air the fan moves:
``dV_ou_a`` is a volume at the outdoor temperature ``T0``, and the air mass
flow is ``air_density(T0) * dV_ou_a`` with the density of dry air at one
standard atmosphere (:func:`tmhp.air_properties.air_density`; 1.42 kg/m³ at
−25 °C, 1.26 at 7 °C, 1.15 at 35 °C). ``NTU_ou [-]``, the outlet temperature
``T_ou_a_out`` (fan heat included) and the air exergy flows use that one mass
flow, so ``c_a * rho(T0) * dV_ou_a * (T_ou_a_out - T0) = E_ou_fan - Q_ref_ou``
within a row. Against the 15 °C standard air of earlier releases the COP at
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
warmer evaporating temperature and a smaller airflow. ``outdoor_wet_coil=False``
is the dry coil of earlier releases, result for result; the new keys then
report the humidity with no water taken out.

.. code-block:: python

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
defrost (each coil frosts at its own evaporating temperature, so the
multipliers differ: capacity 0.843 dry and 0.852 wet, power 0.919 and 0.928):

.. list-table::
    :header-rows: 1
    :widths: 40 30 30

    * -
      - dry coil
      - wet coil (default)
    * - ``T_ref_evap_sat [°C]``
      - −2.32
      - −1.74
    * - ``dV_ou_a [m3/s]``
      - 1.174
      - 1.020
    * - ``E_ou_fan [W]``
      - 109.9
      - 71.4
    * - ``E_tot [W]``
      - 2,173
      - 2,083
    * - ``cop_sys [-]``
      - 2.761
      - 2.881
    * - ``Q_ou_sensible`` / ``Q_ou_latent [W]``
      - 4,456 / 0
      - 3,443 / 1,033
    * - ``w_ou_a_in`` → ``w_ou_a_out [g/kg]``
      - 3.68 → 3.68
      - 3.68 → 3.40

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
  The check against ten catalogue units is in :mod:`tmhp.defrost` (#279).
- **Rating and defaults.** The reference state and the default ``UA_ou_rated``
  are those of the dry coil; ``UA`` is the same wet and dry.
- **Exergy.** The outdoor-air exergy flows are those of a dry air stream; the
  refrigerant side of the coil carries the latent heat and the air side only
  the temperature change, so ``Xc_ou_hx [W]`` of a wet row overstates the
  coil's destruction.

Sink-side mechanics
===================

The sink is a single-node DHW tank (with optional stratification on
the ``_STC_tank`` variant). The tank energy balance is solved
implicitly per step with ``fsolve``, jointly with the refrigerant
cycle.

By default the tank stays full: mains water replaces each litre drawn.
With ``tank_always_full=False`` the level varies instead. The draw lowers
it, and a make-up valve opens when the level reaches
``tank_level_lower_bound`` (0.5) and admits ``dV_tank_w_in_refill``
(1 L/s) until the level is back at ``tank_level_upper_bound`` (1.0). The
valve is followed inside each step, so a step can refill part of its
length. ``prevent_simultaneous_flow`` admits make-up only while nothing
is drawn. A draw that would replace the whole tank in less than 10 s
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

Solar inputs and the collector model
------------------------------------

**Irradiance inputs.** ``I_DN_schedule`` is the **direct-normal**
irradiance (beam on a surface facing the sun) and ``I_dH_schedule`` the
**diffuse-horizontal** irradiance, step averages in W/m². They are not
added: the collector (and the PV array) transposes them to its own plane —
beam ``I_DN·cos θ``, sky diffuse (Perez by default) and ground reflection
(``albedo`` 0.2) — with the sun position of the step. For measured
global-horizontal data (e.g. KMA hourly GHI) split it first with
:func:`tmhp.weather.decompose_ghi_to_poa`, whose ``dni`` / ``dhi`` columns
are these two schedules.

**Site and clock.** The sun position needs where and when:
``latitude`` / ``longitude`` (default Seoul, 37.57 °N 126.98 °E),
``utc_offset_h`` (default 9, KST) and ``start_time``, the local standard
time of simulation second 0 (default 00:00 on 20 March, a year-average sun
path). Set ``start_time`` to the first timestamp of your weather data,
at local midnight so that the boiler's clock schedules agree. A beam given
while the sun is below the horizon for a whole step is dropped with a
warning: it means the site or the clock does not match the data.

**Collector.** :class:`~tmhp.subsystems.SolarThermalCollector` uses the
ISO 9806 / EN 12975 quasi-steady efficiency on the mean fluid temperature,
``Q_u = A·[η0·(K_b·G_b + K_d·G_d) − a1·ΔT_m − a2·ΔT_m²]``, with the ASHRAE
incidence-angle modifier ``K_b = 1 − b0·(1/cos θ − 1)``. ``A_stc`` is the
area the coefficients refer to. The defaults are a representative
single-glazed flat plate (``eta0_stc`` 0.78, ``a1_stc`` 3.6 W/(m²·K),
``a2_stc`` 0.015 W/(m²·K²), ``b0_stc`` 0.10; stagnation about 170 °C at
1000 W/m²); take them from a datasheet for a given product. The pumped
loops circulate the ISO test flow, 0.02 kg/(s·m²) of collector, unless
``dV_stc_w`` is set. The former construction parameters (``A_stc_pipe``,
``alpha_stc``, ``h_o_stc`` …) are accepted with a ``DeprecationWarning``.

**Loop control.** A pumped loop is run by a differential controller. A
stopped pump starts when the idle collector is ``dT_stc_on`` (6 K) above the
sink, provided the run would hold; a running pump runs on while its outlet
stays ``dT_stc_off`` (2 K) above the sink. The gain must exceed the pump
power and the outlet stay below ``T_stc_boil`` (100 °C). Charging the tank
stops at ``T_stc_tank_max`` (85 °C) within the step, and so does circulation
once the outlet reaches ``T_stc_boil`` as the tank warms:
``stc_runtime_fraction [-]`` is the share of the step the loop ran, and the
flow, pump power and delivered heat are step averages. After the tank has
reached its limit the loop starts again only once the tank is 2 K below it.
Every step closes ``Q_sol_stc = (Q_stc_w_out − Q_stc_w_in) + Q_l_stc`` with
``Q_stc_w_out − Q_stc_w_in = Q_solar_tank``.

With the default flow (the ISO test flow) the running outlet is only a few
kelvin above the inlet, so the 2 K stop threshold decides in both directions;
the start threshold matters for low-flow loops (``dV_stc_w``).

**Freeze protection.** The collector carries water (tank water or mains
water), so the system is a drain-back one: while the idle collector is below
``T_stc_freeze`` (4 °C) the loop does not run and the collector is drained.
``stc_freeze_protected [-]`` marks those steps (winter nights, and dull
winter days). ``T_stc_freeze=None`` declares a loop filled with antifreeze
and switches the protection off; a separate antifreeze loop with a heat
exchanger is not modelled.

**Stagnation lock-out.** When the tank is at its limit the loop stops and the
collector idles at its stagnation temperature (``T_stc_stag [°C]``, 130–160 °C
on a clear day). Pumping tank water into an absorber that hot makes steam,
so a loop that a protection holds off while its idle collector is at or above
``T_stc_lockout`` (130 °C) is locked out: it is not started again, even if a
draw cools the tank, until the collector has cooled 10 K below the lock-out
temperature. ``stc_stagnation_lockout [-]`` marks those steps. On a clear
day that fills the tank before noon the loop therefore collects nothing in
the afternoon; ``T_stc_lockout=None`` switches the lock-out off. The
collector has no heat capacity in the model, so its idle temperature is the
equilibrium one of the step.

The pump latch, the limit hold and the lock-out are state of the run: they
travel in ``DynamicState.subsystem_state`` between ``step()`` calls, and a
run starts with all of them cleared.

STC preheat
-----------

A :class:`~tmhp.subsystems.SolarThermalCollector` sits in the mains line
that feeds the tank: mains → collector → tank make-up inlet, while the
mixing valve's cold side takes mains water directly. Only the water that
enters the tank passes the collector, so its flow is the tank's make-up
flow; it is solved together with the tank temperature and the preheated
inflow is the reported ``T_tank_w_in [°C]``. The collector is bypassed
outside the ``preheat_start_hour``–``preheat_end_hour`` window, without a
draw and when it would cool the feed; when its outlet reaches
``T_stc_tank_max`` at the flow the end-of-step tank draws, it is bypassed for
the rest of the step. The mains pressure drives it: no pump power. The
freeze protection applies (bypassed and drained below ``T_stc_freeze``); the
stagnation lock-out does not, there being no pump to hold off. Between draws
the collector has no flow, so on a clear day it idles far above 100 °C
(``T_stc_stag [°C]``) and the next draw passes through it: check that column
before relying on this placement where draws are rare.

.. code-block:: python

   import numpy as np
   import pandas as pd
   import pvlib

   from tmhp import ASHPB_STC_preheat
   from tmhp.subsystems import SolarThermalCollector

   stc = SolarThermalCollector(
       A_stc=4.0,             # 4 m² collector area
       stc_tilt=35.0,
       stc_azimuth=180.0,
       start_time="2026-03-20",   # local time of second 0 (Seoul by default)
   )

   model = ASHPB_STC_preheat(stc=stc, ref="R32")

Drive it the same way as base ASHPB, adding irradiance schedules
(``I_DN_schedule``, ``I_dH_schedule``) — direct-normal and
diffuse-horizontal, both in W/m² per step:

.. code-block:: python

   dt_s          = 60
   n_steps       = 24 * 3600 // dt_s

   # Clear-sky DNI / DHI for Seoul on the start day (step midpoints).
   site  = pvlib.location.Location(37.57, 126.98, "Asia/Seoul")
   times = pd.date_range("2026-03-20", periods=n_steps, freq=f"{dt_s}s", tz="Asia/Seoul")
   sky   = site.get_clearsky(times + pd.Timedelta(seconds=dt_s / 2))
   I_DN  = sky["dni"].to_numpy()
   I_dH  = sky["dhi"].to_numpy()

   T0  = np.full(n_steps, 5.0)
   dhw = np.zeros(n_steps)

   df = model.analyze_dynamic(
       simulation_period_sec = n_steps * dt_s,
       dt_s                  = dt_s,
       T_tank_w_init_C       = 50.0,
       dhw_usage_schedule    = dhw,
       T0_schedule           = T0,
       I_DN_schedule         = I_DN,
       I_dH_schedule         = I_dH,
   )

To quantify the contribution, run the same schedules through a base
``AirSourceHeatPumpBoiler`` and difference the daily compressor
energy:

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   base = AirSourceHeatPumpBoiler(ref="R32").analyze_dynamic(
       simulation_period_sec = n_steps * dt_s,
       dt_s                  = dt_s,
       T_tank_w_init_C       = 50.0,
       dhw_usage_schedule    = dhw,
       T0_schedule           = T0,
   )

   def daily_kwh(s, dt_s=dt_s):
       return float(s.sum()) * dt_s / 3.6e6

   saving = daily_kwh(base["E_cmp [W]"]) - daily_kwh(df["E_cmp [W]"])
   print(f"STC preheat saving: {saving:.2f} kWh/day")

.. autoclass:: tmhp.ASHPB_STC_preheat
    :no-index:
    :members:
    :show-inheritance:

STC tank loop
-------------

.. autoclass:: tmhp.ASHPB_STC_tank
    :members:
    :show-inheritance:
    :no-index:

UV lamp
-------

A :class:`~tmhp.subsystems.UVLamp` (``uv=`` on the base boilers and the PV +
ESS variants) switches on ``num_switching`` times per ``period_sec`` for
``exposure_sec`` each. Each step reports the lamp's step-average power
``E_uv [W]`` (the schedule integrated over the step, so a 12 s exposure is
12 s of lamp energy at any ``dt_s``) and the heat it gives the tank water,
``Q_uv_tank = heat_to_water_fraction · E_uv``. The default fraction 0.9
assumes the lamp in a quartz sleeve inside the tank (its UV, light and heat
all end in the water) and its ballast (about 90 % efficient) in the control
box outside; set 1.0 when both are inside the tank boundary.

``E_tot [W]`` includes the lamp: ``E_tot = E_cmp + E_ou_fan + E_uv`` on the
base boiler (``E_pmp`` in place of the fan on the ground- and water-source
boilers). The PV + ESS variants route that ``E_tot``, so the lamp is counted
once. COP columns (``cop_ref``, ``cop_sys``) describe the heat-pump cycle and
do not include the lamp.

PV + ESS
--------

:class:`~tmhp.subsystems.PhotovoltaicSystem` generation feeds the
compressor and auxiliaries; an :class:`~tmhp.subsystems.EnergyStorageSystem`
buffers midday surplus for evening load; grid import covers
whatever the two cannot supply.

**No grid export.** DC power that neither the heat pump nor the battery can
take is discarded and reported as ``E_dump [W]``; nothing is sold to the grid
(a large array on a small load dumps a large share of its output).

**Where the efficiencies act.** The charge controller (``eta_ctrl``) sits between
the array output ``E_pv_out`` and ``E_ctrl_out``; the battery efficiencies
(``eta_ess_chg``, ``eta_ess_dis``) act inside the battery; the inverter
(``eta_inv``, ``0 < eta_inv <= 1``) acts on the DC power that reaches it, i.e.
PV direct plus battery discharge. Every loss is a result column, so each step
closes (all in W)::

   E_pv_out  = Q_l_ctrl + E_pv_to_inv + E_ess_chg + E_dump
   E_tot     = E_inv_out + E_grid_import
   E_inv_out = eta_inv * (E_pv_to_inv + E_ess_dis),   Q_l_inv = (1 - eta_inv) * (E_pv_to_inv + E_ess_dis)
   E_ess_chg - E_ess_dis = C_ess_max * dSOC_ess/dt + Q_l_ess

``E_tot`` is the whole electric draw of the system: compressor, ``E_ou_fan``
(outdoor fan) and the UV lamp ``E_uv`` when one is attached. ``E_inv_out`` is the
AC power out of the inverter only (it excludes ``E_grid_import``). ``cop_grid`` is
``Q_tank_w_out / E_grid_import`` and is NaN while the import is at most 1 mW
(``tmhp.subsystems.GRID_IMPORT_FLOOR_W``): without a grid draw there is no
meaningful ratio.

The battery state of charge belongs to the run: every ``analyze_dynamic`` starts
from ``ess.SOC_init`` again, so the same model run twice gives the same result.

.. code-block:: python

   from tmhp import ASHPB_PV_ESS
   from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem

   model = ASHPB_PV_ESS(
       pv  = PhotovoltaicSystem(),
       ess = EnergyStorageSystem(),
       ref = "R32",
   )

   # Pass I_DN_schedule + I_dH_schedule to analyze_dynamic exactly
   # as you would for ASHPB_STC_preheat.

.. figure:: ../_static/pv_ess_energy_balance.svg
    :alt: Two-panel daily energy balance for the PV + ESS scenario.
        Panel (a) is the timeseries of PV generation, HP load, and
        grid import. Panel (b) is the stacked-bar daily ledger of
        where PV ended up and where HP load came from.
    :align: center
    :width: 100%

    24-hour ``ASHPB_PV_ESS`` run with a clear-sky irradiance profile
    and default ``PhotovoltaicSystem`` / ``EnergyStorageSystem`` sizes.
    Panel (b) makes the sizing tradeoff readable: shrinking the ESS
    column on the left would push more of the right-hand bar from
    "PV" to "Grid". Generated by
    ``scripts/visualization/pv_ess_energy_balance.py``.

.. autoclass:: tmhp.ASHPB_PV_ESS
    :no-index:
    :members:
    :show-inheritance:

.. _ashpb-api:

API reference
=============

.. automodule:: tmhp.air_source_heat_pump_boiler
    :members:
    :undoc-members:
    :show-inheritance:

.. automodule:: tmhp.ashpb_stc_preheat
    :members:
    :undoc-members:
    :show-inheritance:

.. automodule:: tmhp.ashpb_stc_tank
    :members:
    :undoc-members:
    :show-inheritance:

.. automodule:: tmhp.ashpb_pv_ess
    :members:
    :undoc-members:
    :show-inheritance:

Validation
==========

ASHPB runs in the shared catalogue parity harness together with the
air-to-air ASHP: 17 manufacturer units are registered and 15 are adopted
into the headline figures (the Samsung EHS Mono HT Quiet R32 14 kW unit is
one of them). The earlier 15-point Samsung comparison used a dedicated
parameter set and is superseded. See :doc:`../validation/index` for the
parity plot, per-unit results and the held catalogues.
