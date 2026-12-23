.. rst-class:: model-theory

===========
GSHP theory
===========

.. |gshp| raw:: html

   <span class="glossary" data-term="gshp">GSHP</span>

A |gshp| moves heat between a borefield and room air. For a requested heat rate
``Q_r_iu``, positive for cooling and negative for heating, the model finds the
refrigerant cycle that fits the loop liquid on one side and the room on the other,
with the least electrical input. A request smaller than what the compressor delivers at
its lowest speed leaves the unit off. The :doc:`GSHP guide </models/gshp>` has a
working example and the main inputs.

Overview
========

.. system-diagram:: gshp gshp-cooling
   :name: gshp-system-diagram
   :static:

   Heating: a default 4 kW machine with one borehole of 150 m warms a 20 °C room
   with 3 kW. Cooling: it takes 3 kW from a 27 °C room.

The liquid that enters the heat pump comes from the response of the ground, which
remembers every load of the run (:doc:`/concepts/shared/ground-response`). The ground
starts at 16 °C (``Ts``). On the other side a room temperature ``T_a_room`` stands for
the building. ``T0`` is the reference (dead-state) temperature in °C for exergy and
for the reported air energy flows; it does not change ``cop_sys`` or ``E_tot``.

What the COP includes
---------------------

.. math::

   \begin{aligned}
   \mathrm{COP}_{sys} &= \frac{|Q_{a,iu,out} - Q_{a,iu,in}|}{E_{tot}} \\
   E_{tot} &= E_{cmp} + E_{fan,iu} + E_{pmp}
   \end{aligned}

* The numerator is the heat the room air receives or gives up, as for the
  :doc:`ASHP <ashp>`. The heat of the indoor fan is in it once.
* The denominator holds the compressor, the indoor fan and the **whole loop pump**. A
  standard rating can draw this boundary elsewhere.
* ``cop_ref [-]`` is the duty of the indoor coil over the compressor input alone.
  Requests, rated capacity and part-load ratio are also duties of the coil.

.. dropdown:: The COP of a season, and rows without a COP

   The COP of a season is the delivered heat of all steps over their electricity,
   for heating and cooling apart. A row that is off has no COP (NaN). So has a row in
   which the fan heat turns the air flow around: ``indoor_heat_direction_valid`` is then
   ``False``.

.. _gshp-defaults:

Defaults that follow the capacity
=================================

``GroundSourceHeatPump(hp_capacity=...)`` is a complete machine. The loop, the
borefield and the indoor airflow are sized from the capacity:

.. list-table::
   :class: stack-narrow stack-term
   :header-rows: 1
   :widths: 24 44 16 16

   * - Input left out
     - Default
     - 4 kW
     - 30 kW
   * - ``ground_flow_ref_lpm``
     - The rated heat from the ground changes the loop temperature by 3 K
     - 15.4 L/min
     - 115.3 L/min
   * - ``E_pmp``
     - 21.3 W per kW of capacity
     - 85 W
     - 640 W
   * - ``N_1`` × ``N_2``, ``H_b``
     - The smallest near-square field of 100 m boreholes that stays within 50 W/m
     - 1 × 1
     - 3 × 2
   * - ``dV_iu_fan_a_rated``
     - ``0.0491 × kW + 0.1305`` m³/s
     - 1,177 m³/h
     - 5,773 m³/h

The indoor airflow grows more slowly than the capacity, so a larger machine has a lower
COP at its rating point. In heating, with brine at 0 °C and a room at 20 °C, the COP is
3.94 at 4 kW and 3.58 at 30 kW. In cooling, with brine at 25 °C and a room at 27 °C, it
is 5.76 and 4.93.

A value you give replaces its default. Giving any one of ``N_1``, ``N_2`` and ``H_b``
fixes the borefield, with 1, 1 and 100 m for the others; flow and pump power still
follow the capacity. The conductances of the coils come from approach temperatures
(:doc:`/validation/defaults`).

The constructor warns about two sizes that do not fit the machine:

* **Laminar flow in the U-tube** at the rated loop flow (``Re_bhe_ref`` below 2300), for example when
  a flow was not scaled with the number of parallel boreholes. The resistance of the borehole roughly
  doubles.
* **More than 80 W/m** at the rated heat from the ground (``q_bhe_rated``), in a
  borefield you sized.

.. dropdown:: Where each default comes from

   **Loop flow.** ``0.75 × hp_capacity / (ρc × 3 K)``, with ``ρc`` of the loop
   liquid: 14.3 and 107.5 L/min for a loop of water. In cooling the loop carries 1.2 ×
   the capacity and changes by about 4.8 K. Parallel boreholes share the flow equally
   (:func:`tmhp.ground_defaults.default_ground_flow_lpm`).

   **Pump power.** ASHRAE pumping grade B, 75 W per ton
   (:func:`tmhp.pump.default_ground_pump_power`). It applies while the hydraulic pump
   model is off (:doc:`/concepts/shared/ground-flow`).

   **Borefield.** :func:`tmhp.ground_defaults.default_borefield_layout`.

   **Laminar flow.** The film coefficient is that of ``Nu = 3.66``, interpolated to the
   turbulent correlation between ``Re`` 2300 and 4000.

   **Indoor airflow.** The largest blower airflow that water-to-air units of the
   capacity publish, by their cooling rating. The catalogue rows cover 4.7 to 21.6 kW.
   Both capacities of the table lie outside, which ``default_input_estimates`` reports
   as ``extrapolated``.

   **Indoor fan power.** The indoor fan's rated power ``E_iu_fan_rated`` is that airflow times
   ``dP_iu_fan_rated`` over ``eta_iu_fan_rated`` (60 Pa and 0.6) unless the rated
   power is given itself, from a catalogue fan power, as ``E_iu_fan_rated`` (the
   two ways together are refused). At that airflow the default fan curve draws
   0.998 of it.

   **Fan limits.** ``dV_iu_fan_a_min`` and ``dV_iu_fan_a_max`` are absolute flows. They
   are read against the default rated airflow unless you give ``dV_iu_fan_a_rated`` too.

   **Indoor coil.** ``UA_iu_rated`` is the conductance that leaves the supply air
   2.79 K from the condensing temperature at the rated duty and this airflow. The same
   value serves cooling, where the coil is dry. ``indoor_approach_max_K`` defaults to
   25 K.

   **Air density.** The coil takes the density of the room air it draws in
   (:ref:`ashp-air-density`). Airflows are volumes at the coil inlet, and the
   transfer units of the coil, the fan heat and the air energy flows use the mass flow.
   Room air at 20 to 27 °C is 1.7 to 4.0 % lighter than standard air of 15 °C.

Part load: the bottom of the range and unmet load
=================================================

.. chart:: operating-map
   :data: operating-map-gshp
   :name: gshp-operating-map-chart
   :alt: The duties the default 4 kW GSHP runs at, over the temperature of the liquid that arrives from the borefield, for heating a 20 °C room and for cooling a 27 °C room. In heating the smallest duty rises from 1.1 kW at 0 °C to 1.8 kW at 20 °C and the largest from 7.2 to 7.7 kW. In colder liquid the freezing limit lowers the largest duty, to 4.0 kW at −5 °C.

   The default 4 kW machine at steady state. A request below the coloured area leaves
   the unit off. A request above it runs at the line on its edge or just below it, held
   by the limit named there. The dotted line is the nameplate duty.

* **A request below the smallest duty is not run.** At every operating point tried, the
  compressor at ``rps_min`` delivers more. The row is off, with no heat and no power and
  the whole request in ``Q_unmet [W]``. Its ``failure_reason`` is
  ``"compressor_min_speed"``, and ``Q_min [W]`` is the least the lowest speed delivers.
  In a dynamic run the step puts no load on the ground, and the borehole recovers
  through it.
* **A request above the largest duty runs at the largest.** ``capacity_clamped`` is
  ``"max"``, ``Q_max [W]`` is the duty delivered, and ``capacity_binding`` names the
  limit.

An :ref:`OperatingLimitWarning <operating-limit-warning>` says the same in words.
No standby power is added while the unit is off.

.. dropdown:: Four requests at the bottom of the range

   The least the speed floor delivers is about 1.06 kW in heating from a 0 °C
   borehole wall and 1.14 kW in cooling into a 25 °C one (30 °C outdoor, 26 °C
   room): 27 % and 29 % of the nameplate. Just above it the indoor fan turns at its
   smallest airflow, and the COP falls (2.95 against 4.00 at 2 kW).

   .. list-table:: 4 kW R32 unit, heating at 20 °C room and 0 °C borehole wall
      :name: gshp-heating-example
      :class: stack-narrow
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
        - 362 W
        - 2.95
        - 750 W
        - 0 W
      * - 2 000 W
        - 2 000 W
        - 505 W
        - 4.00
        - 1 569 W
        - 0 W

.. dropdown:: How the smallest and the largest duty are found

   **Smallest.** No minimum output is set beforehand (:mod:`tmhp.min_capacity`). Each
   request is searched for an operating point that delivers it, at or above
   ``rps_min`` and inside the airflow range of the fan. ``Q_min [W]`` is the least of
   the deliveries at ``rps_min`` that this search met; it is a diagnostic, and NaN on
   every other row.

   **Largest, at the highest speed.** The delivered heat then hardly depends on
   the indoor airflow: it varies by a tenth of a percent across the approaches the fan
   can serve, while the electrical input varies by several percent. Heat within 0.5 %
   of the largest therefore counts as the same ceiling. Among those candidates the one
   of least total input is reported, normally with the fan at its largest airflow.

   **Largest, at another limit.** The ceiling is found by bisection on the duty and
   solved as that duty, so its row is the operating point of least input too.

   **With a prescribed or optimised ground flow**
   (:doc:`/concepts/shared/ground-flow`) the answer is the same. A request that puts
   the compressor on its speed floor at every flow tried is off, and ``Q_min [W]`` is
   the least delivery the flows gave. A variable flow that runs the request
   continuously at some flow runs there.

Source-side mechanics
=====================

The borehole is that of the :doc:`GSHPB <gshpb>`: a g-function for the ground and a
dynamic model of fluid, pipe and grout (:doc:`/concepts/shared/ground-response`).
The dynamics matter for a machine that cycles:
with 10 min on / 20 min off the fluid entering the heat pump is 3.1 K warmer in
heating and 4.3 K cooler in cooling than the steady borehole gives
(``borehole_dynamics=False``).

The loop liquid is 25 % ethylene glycol by default and is never colder than −8.0 °C, its
freezing point plus 3 K. The default 4 kW machine has a system COP of 3.63 at nameplate
from a 0 °C borehole wall, and its liquid leaves at −6.6 °C. A loop of water stops at
3 °C and is off at that point (``failure_reason == "source_fluid_freezing"``).
:doc:`/concepts/shared/loop-liquid` has the other liquids and shows how the limit
reduces the duty.

.. dropdown:: Inside a dynamic step

   ``analyze_dynamic`` closes the ground fluid inside each step. The borehole wall of
   step ``n`` is the step mean of its response to every load so far, the step's own
   included. The fluid temperature follows from it through ``R_b*`` and the loop flow.
   The cycle of a row is solved with the ``T_bhe_f_out [°C]`` reported in that row:
   the evaporating temperature of a heating row is always below the fluid, and the
   condensing temperature of a cooling row above it. ``T_bhe [°C]`` is the physical
   wall of the borehole.

Sink-side mechanics
===================

The room is a temperature and a load, as for the :doc:`ASHP <ashp>`; the model has no
building. The sign of ``Q_r_iu`` selects the mode, and zero is off.

Empirical alternative
=====================

:class:`tmhp.GroundSourceHeatPumpEmpirical` replaces the refrigerant cycle with the
capacity and power curves of one catalogue machine and keeps the borehole. It serves
parametric studies in which part load does not matter: its COP does not change with
the load.

.. dropdown:: Curves, range and conventions of the empirical model

   **Curves.** The ClimateMaster TCH072 ground-loop curves of the EnergyPlus dataset
   ``WaterToAirHeatPumps.idf`` (EquationFit) give full-load capacity and power at the
   rated airflow. They have no part-load term and no compressor speed, so no request is
   too small. A request above the available capacity ``Q_cap`` is served at that ceiling
   with ``capacity_clamped = "max"``.

   **Range.** Entering water −1.25 to 32.06 °C in heating and 9.85 to 48.72 °C in
   cooling; entering air 9.85 to 26.51 °C dry-bulb in heating and 9.85 to 23.73 °C
   wet-bulb in cooling. Outside it the unit does not run for that step, with
   ``failure_reason == "outside_curve_domain"``. The entering water is judged as it is
   at the end of the step: cold ground that the heat rejection of the step
   brings into range still runs, and so does warm ground in heating. The entering air is
   the ``T_a_room`` input (27 °C in cooling and 21 °C in heating when omitted).

   **Conventions.** They differ from the refrigerant-cycle model:

   * The borehole load ``q_b`` is positive for injection, in W/m.
   * ``T_b``, ``T_f``, ``T_f_in`` and ``T_f_out`` are in kelvin.
   * ``COP`` is 0 when the unit is idle.
   * The entering water is the mean fluid temperature minus half the temperature change
     of the loop.
   * The refrigerant temperatures of the exergy terms are 3 K from the ground fluid and
     15 K from the room air.
   * The indoor airflow ``dV_a`` carries the served heat across a 10 K change at the
     density of the room air. The design airflow of the fan curve is that change in
     15 °C standard air at the rated capacity.
   * The borehole resistance takes water at the initial ground temperature ``T_g``
     (1.14 mPa s at 15 °C).

   :meth:`~tmhp.GroundSourceHeatPumpEmpirical.system_update` advances the model by a
   step.
