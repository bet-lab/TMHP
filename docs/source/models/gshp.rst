===================================================
Ground-source heat pump (GSHP — space conditioning)
===================================================

.. |gshp| raw:: html

   <span class="glossary" data-term="gshp">GSHP</span>

|gshp| heats or cools a room using a borehole field. Specify a negative
load for heating and a positive load for cooling.

.. container:: model-navigation

   `Overview`_
   `Base usage`_
   `Physics <Source-side mechanics_>`__
   `API reference`_
   :doc:`Result keys </concepts/result-keys>`

Overview
========

``GroundSourceHeatPump`` solves the refrigerant cycle and the response
of the ground loop. Use ``Q_r_iu`` for the requested heat rate in watts.
``T0`` is the outdoor air temperature in °C. The ground temperature
defaults to 16 °C.

For quick parametric studies that do not need the full refrigerant
cycle, :class:`tmhp.GroundSourceHeatPumpEmpirical` provides a simpler
EnergyPlus EquationFit COP model with the same borehole-response
backbone.

Base usage
==========

.. code-block:: python

   from tmhp import GroundSourceHeatPump

   gshp = GroundSourceHeatPump(
       ref="R410A",
       N_1=1, N_2=1,
       H_b=150.0,
   )

   result = gshp.analyze_steady(
       Q_r_iu=-3_000, T0=7, T_a_room=20
   )
   t1 = result["T_ref_cmp_in [°C]"]
   t2 = result["T_ref_cmp_out [°C]"]
   cop = result["cop_sys [-]"]
   print(f"1 Suction {t1:.2f} °C")
   print(f"2 Discharge {t2:.2f} °C")
   print(f"System COP {cop:.2f}")

The quick start shows how to print :ref:`all seven refrigerant states <first-cycle-states>` from the same result.

Defaults that follow the capacity
=================================

``GroundSourceHeatPump(hp_capacity=..., ref=...)`` is a complete machine.
Everything on the ground side and the indoor airflow is sized from the
capacity, so the rating-point COP is the same from 1 to 100 kW:

.. list-table::
   :header-rows: 1
   :widths: 26 44 30

   * - Input left out
     - Default
     - 4 kW / 30 kW
   * - ``ground_flow_ref_lpm``
     - ``0.75 × hp_capacity / (ρc × 3 K)``: the rated source-side heat
       changes the loop temperature by 3 K (about 4.8 K in cooling, where
       the loop carries 1.2 × the capacity). Parallel boreholes share it
       equally.
     - 15.4 / 115.3 L/min (25 % ethylene glycol; 14.3 / 107.5 of water)
   * - ``E_pmp``
     - ASHRAE pumping grade B, 75 W per ton (21.3 W per kW) of capacity.
       Used when the hydraulic pump model is off.
     - 85 / 640 W
   * - ``N_1``, ``N_2``, ``H_b`` (all three)
     - Smallest near-square field of 100 m boreholes that keeps the rated
       source-side heat within 50 W/m.
     - 1 × 1 / 3 × 2
   * - ``dV_iu_fan_a_rated``
     - Largest blower airflow water-to-air units of that capacity publish:
       ``0.0491 × kW + 0.1305`` m³/s (cooling-rated; both capacities here lie
       outside the 4.7 to 21.6 kW of the catalogue rows, which
       ``default_input_estimates`` reports as ``extrapolated``).
     - 1 177 / 5 773 m³/h

The indoor fan draws ``E_iu_fan_rated`` at that airflow: the airflow times
``dP_iu_fan_rated`` over ``eta_iu_fan_rated`` (60 Pa and 0.6) unless the rated
power is given itself, from a catalogue fan power, as ``E_iu_fan_rated`` (the
two ways together are refused).

The helpers are :func:`tmhp.ground_defaults.default_ground_flow_lpm`,
:func:`tmhp.ground_defaults.default_borefield_layout` and
:func:`tmhp.pump.default_ground_pump_power`. A value you supply replaces its
default. Giving any one of ``N_1``, ``N_2`` or ``H_b`` fixes the borefield as
given (the others take 1, 1 and 100 m); the flow and the pump power still
follow the capacity unless you give them too.

Two sizing slips are reported with a ``UserWarning`` at construction instead
of being solved silently:

* a U-tube that is **laminar** at the reference flow (``Re < 2300``, for
  example a flow that was not scaled with the number of parallel boreholes).
  The borehole resistance is evaluated for laminar flow (film coefficient
  ``Nu = 3.66``, interpolated to the turbulent correlation between
  ``Re`` 2300 and 4000) and roughly doubles. The Reynolds number is the
  model attribute ``Re_bhe_ref``.
* a borefield you sized that carries more than **80 W/m** at the rated
  source-side heat (attribute ``q_bhe_rated``).

The default indoor coil (``UA_iu_rated``) is the effective conductance that,
at the rated duty and this airflow, leaves the supply air 2.79 K from the
condensing temperature: the leaving-end approach water-to-air units print at
their rating point (:doc:`/validation/defaults`, *Heat-exchanger
conductance*). The same value serves cooling (the coil is dry). The earlier
default, ``0.08 × hp_capacity``, needed an indoor approach of 18 K for the
default 4 kW unit: supply air at 30 °C and condensing at 38 °C in heating
from a 20 °C room, supply air at 17 °C and evaporating at 8.6 °C in cooling
from 27 °C; a larger unit moves less air per kW and needed more (20 K at
8 kW: supply air at 33 °C and 14 °C). ``indoor_approach_max_K`` defaults to
25 K.

The indoor coil takes the density of the room air it draws in, as the coils of
:doc:`ashp` do (:ref:`ashp-air-density`): ``dV_iu_a [m3/s]`` and the fan
references and limits are volumes at the coil inlet, and the coil NTU, the fan
heat, the reported air energy flows and the air exergy all use the mass flow
``air_density(T_a_room) * dV_iu_a``. Room air at 20 to 27 °C is 1.7 to 4.0 %
lighter than the 15 °C standard air (1.225 kg/m³) earlier releases used. For
the default 4 kW unit as it was then (400 cfm per ton indoors): at a 0 °C
borehole wall and a 20 °C room the system COP
is 0.4 % lower at nameplate (3.508 → 3.495) and 0.2 % lower at half load;
at the ISO 13256-1 cooling point (liquid 25 °C, room 27 °C) the compressor
runs 1.4 % faster at nameplate.

.. note::

   Until November 2026 the defaults were fixed at the values of the 4 kW
   machine (20.04 L/min, 100 W, one borehole) and the indoor airflow was
   0.0002 m³/s per W (2 880 m³/h for 4 kW), then 5.37e-5 m³/s per W
   (400 cfm per ton, 773 m³/h for 4 kW). A larger machine then ran on the
   small loop: at 30 kW the system COP of rated heating against a 0 °C
   borehole wall fell from 3.8 to 2.1 and some rating points had no
   solution; 100 kW could not be constructed. To reproduce
   results from before, pass ``ground_flow_ref_lpm=20.04, E_pmp=100, N_1=1,
   N_2=1, dV_iu_fan_a_rated=0.0002 * hp_capacity,
   indoor_approach_max_K=20``. Fan limits given as absolute flows
   (``dV_iu_fan_a_min/max``) are read against the new reference airflow
   unless ``dV_iu_fan_a_rated`` is given as well.

Source-side mechanics
=====================

Same g-function-based borehole as :doc:`gshpb`. See that page for the
detailed mechanic and the g-function figure. As there, the borehole is
dynamic by default (heat capacity of fluid, pipe and grout, fluid transit;
``borehole_dynamics=False`` gives the steady borehole, see
:doc:`ground-response`): with 20 min on / 40 min off the fluid entering the
heat pump is 2.0 K warmer in heating and 3.4 K cooler in cooling than the
steady borehole gives, and ``T_bhe [°C]`` is the physical borehole wall.

``source_fluid`` names the ground-loop liquid (:ref:`source-fluid`): 25 %
ethylene glycol by default (``"MEG-25%"``, freezing at -11.0 °C), or
``"water"``, or another mixture such as ``"MPG-30%"``. The loop liquid is
never colder than its freezing point plus 3 K -- -8.0 °C for the default,
3 °C for water. A heating duty that would chill it further is reduced to the
largest one that does not (``capacity_clamped == "max"``,
``capacity_binding == "source_fluid_freezing"``), and when none does the unit
is off with ``failure_reason == "source_fluid_freezing"``. On the compressor's
speed floor the running machine has no smaller state, and a duty without an
operating point does not run: a minimum-speed machine that leaves the liquid
below the limit is off at every request. The limit is checked only where the
request has an operating point: a request the speed floor delivers more than
is off for that (``"compressor_min_speed"``), whatever the liquid would do. Cooling
warms the loop and is not affected unless the ground itself is below the
limit. The ISO 13256-1 ground-loop heating point (liquid entering at 0 °C,
leaving near -3 °C) and a 0 °C borehole wall are antifreeze conditions, which
the default runs:

.. code-block:: python

   gshp = GroundSourceHeatPump()                                        # 4 kW, 25 % ethylene glycol
   gshp.analyze_steady(Q_r_iu=-4000, T0=0, T_a_room=20, T_bhe_wall=0)   # leaves at -6.8 °C, system COP 3.70
   GroundSourceHeatPump(source_fluid="water").analyze_steady(
       Q_r_iu=-4000, T0=0, T_a_room=20, T_bhe_wall=0
   )                                                                    # off: source_fluid_freezing

The default flow keeps the 3 K loop difference with the loop liquid's heat
capacity (15.4 L/min of the default glycol for 4 kW, 14.3 of water) and the
borehole resistance is evaluated with its viscosity at 0 °C, the liquid inlet
of the heating rating point (0.168 m K/W against 0.163 for water at 4 kW;
see :mod:`tmhp.source_fluid` for the design temperature of the viscosity). In the default 26 mm U-tube the default glycol is
turbulent down to about 2.6 kW per borehole; a smaller machine, or 25-30 %
propylene glycol below about 4 kW per borehole, is laminar: the constructor
then warns and ``R_b`` is about half as large again, so give a larger
``ground_flow_ref_lpm`` for such a loop. What does not follow the loop liquid
(the hydraulic pump model, the coupled ground-flow solver, the dynamic
borehole response) is listed in :ref:`source-fluid`.

In ``analyze_dynamic`` the ground fluid is closed inside each step: the
borehole wall of step ``n`` is the step mean of its response to every load
so far, the step's own included, and the fluid temperature follows from it
through ``R_b*`` and the loop flow. The cycle of a row is solved with the
``T_bhe_f_out [°C]`` reported in that row, so a heating row always has its
evaporating temperature below the fluid and a cooling row its condensing
temperature above it. (Earlier versions solved the cycle with the fluid left
by the previous step; after an off period the first step then ran on
undisturbed ground.)

Sink-side mechanics
===================

A zone temperature / load proxy stands in for the building, as in
:doc:`ashp`. The indoor-unit load ``Q_r_iu`` selects operating mode:
positive values are cooling, negative values are heating, and zero
values are off operation.

Part load: the bottom of the range and unmet load
=================================================

The compressor modulates between ``rps_min`` and ``rps_max``. A request
outside what the unit delivers over that range is still answered, and the row
says how — the same convention as :doc:`ashp`.

**A request without an operating point** is not run (:mod:`tmhp.min_capacity`).
There is no minimum output set beforehand: each request is searched for an
operating point that delivers it, at or above ``rps_min`` and inside the fan's
airflow range. Where the compressor at its minimum speed delivers more at
every point tried, the row is the off state — no heat, no power (the loop pump
is off with the compressor), NaN COP — with ``failure_reason ==
"compressor_min_speed"``, ``capacity_clamped == "min"``, the whole request in
``Q_unmet [W]`` and the least of those deliveries in ``Q_min [W]``, a
diagnostic (NaN on every other row).

.. list-table:: 4 kW R32 unit, heating at 20 °C room and 0 °C borehole wall
   :header-rows: 1
   :widths: 20 16 16 16 16 16

   * - Request
     - ``Q_ref_iu``
     - ``E_tot``
     - ``cop_sys``
     - ``Q_bhe``
     - ``Q_unmet``
   * - 200 W
     - 0 W (off)
     - 0 W
     - NaN
     - 0 W
     - 200 W
   * - 1 000 W
     - 0 W (off)
     - 0 W
     - NaN
     - 0 W
     - 1 000 W
   * - 1 065 W (just above ``Q_min``)
     - 1 065 W
     - 361 W
     - 2.96
     - 751 W
     - 0 W
   * - 2 000 W
     - 2 000 W
     - 505 W
     - 4.00
     - 1 569 W
     - 0 W

The least the speed floor delivers is about 1.06 kW in heating from a 0 °C
borehole wall and 1.14 kW in cooling into a 25 °C one (30 °C outdoor, 26 °C
room) — 27 % and 29 % of the nameplate. Just above it the only operating
points turn the indoor fan down to its smallest airflow, and the COP falls
(2.96 against 4.00 at 2 kW).

**In a dynamic run** a step without an operating point is an off step:
it adds no load to the ground history, and the borehole recovers through it as
through any other off step. The fluid temperatures of every row follow from
the load it puts on the ground.

**Above the maximum capacity** the unit runs flat out
(``capacity_clamped == "max"``): ``Q_ref_iu [W]`` is the ceiling,
``Q_max [W]`` repeats it and ``capacity_binding`` names what set it.
``Q_request [W]`` (signed, as asked) and ``Q_unmet [W]`` (the part of the
request that is not delivered) are on every row.

A request that is not delivered in full is also said in words:
``analyze_steady`` issues one ``tmhp.OperatingLimitWarning`` for a point that
runs at its ceiling or does not run at all (the request, what is delivered,
the limit and what removes it), and ``analyze_dynamic`` one at the end of a
run with the steps stopped or limited and the unmet energy; the totals are in
``df.attrs["operating_limits"]`` (:ref:`operating-limit-warning`).

With the compressor at ``rps_max`` the delivered heat hardly depends on the
indoor airflow -- it varies by a tenth of a percent across the approaches the
fan can serve, while the electrical input varies by several percent. The
ceiling row is therefore not the candidate of largest heat: heat within 0.5 %
of the largest counts as the same ceiling, and among those candidates the one
of least total input is reported, normally the fan at its largest airflow
(the least lift). A ceiling found by bisection on the duty (a coil or an
envelope limit, ``capacity_binding`` other than ``"compressor"``) is solved
as that duty, so its row is the least-input operating point of the duty too.

No standby power is added while the unit is off.

The coupled ground-flow solver (:doc:`ground-flow`: a prescribed ground flow,
or ``ground_flow_control`` other than plain constant flow) answers the same
way: a request whose closure puts the compressor on its speed floor at every
flow tried is the off row with ``failure_reason == "compressor_min_speed"``,
and ``Q_min [W]`` is the least floor delivery the flows gave. A variable flow
that runs the request continuously at some flow runs there.

COP boundary
============

The physics-based GSHP uses the same final indoor-air delivery definition as
:doc:`ashp`: ``cop_sys [-] = abs(Q_a_iu_out - Q_a_iu_in) / E_tot``.
The actual airflow and common outdoor reference temperature define both
air energy flows. The final outlet includes indoor fan heat once. The
denominator retains the compressor, indoor fan and **entire ground-loop
pump** electricity; this boundary may differ from a standard unit rating.
``Q_r_iu``, rated capacity, PLR and the optimisation remain coil-duty based;
``cop_ref [-]`` remains coil duty divided by compressor electricity.
Active zero-flow or opposite-mode air delivery is flagged by
``indoor_heat_direction_valid = False`` and reported with NaN system COP.
Off states have zero air energy flows and NaN COP.

Seasonal performance uses integrated actual air delivery divided by integrated
system electricity, separately by mode. Legacy outputs through ``c5d673e``
use coil-duty COP; regenerate them before comparing to the final-air metric.
The empirical alternative and DHW models retain their existing definitions.

Empirical alternative
=====================

:class:`tmhp.GroundSourceHeatPumpEmpirical` uses the ClimateMaster TCH072
ground-loop curves shipped with EnergyPlus (``WaterToAirHeatPumps.idf``). The
curves give full-load capacity and power at the rated air flow and have no
part-load term, so the COP does not change with part load (the model has no
compressor speed, and no request is off below a minimum speed) and a
request above the available capacity ``Q_cap`` is served at that ceiling
with ``capacity_clamped = "max"``. Outside the fitted range — entering water
−1.25 to 32.06 °C in heating and 9.85 to 48.72 °C in cooling, entering air
9.85 to 26.51 °C dry-bulb in heating and 9.85 to 23.73 °C wet-bulb in
cooling — the unit does not run for that step and ``failure_reason`` is
``"outside_curve_domain"``. The water temperature is judged at the
converged entering water of the step, so cold ground that the step's own
heat rejection brings into range (or warm ground in heating) still runs. The room (entering-air) temperature is the
``T_a_room`` input (27 / 21 °C when omitted).

Its conventions differ from the refrigerant-cycle model: the borehole load
``q_b`` is injection-positive W/m, temperatures ``T_b``, ``T_f``, ``T_f_in``
and ``T_f_out`` are in kelvin, ``COP`` is 0 when idle, the entering-water
temperature is the mean fluid temperature minus half the loop temperature
change, and refrigerant temperatures for the exergy terms use fixed
approaches (±3 K to the ground fluid, ∓15 K to the room air). The indoor
airflow carries the served heat across a 10 K change at the density of the
room air (``dV_a``); the design airflow of the fan curve is that change in
15 °C standard air at the rated capacity. The borehole resistance takes water
at the initial ground temperature ``T_g`` (1.14 mPa s at 15 °C).

.. autoclass:: tmhp.GroundSourceHeatPumpEmpirical
    :members:
    :show-inheritance:
    :no-index:

.. _gshp-api:

API reference
=============

.. automodule:: tmhp.ground_source_heat_pump
    :members:
    :undoc-members:
    :show-inheritance:

.. automodule:: tmhp.gshp_empirical
    :members:
    :undoc-members:
    :show-inheritance:

See :doc:`ground-flow` for opt-in flow-dependent component physics, optimal pump
control, source boundaries, and feasibility diagnostics.
