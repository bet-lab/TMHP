.. The page's title before it was shortened: saved links to it keep working.

.. _ground-source-heat-pump-gshp-space-conditioning:

==============================
Ground-source heat pump (GSHP)
==============================

.. |gshp| raw:: html

   <span class="glossary" data-term="gshp">GSHP</span>

|gshp| heats or cools a room using a borehole field. Specify a negative
load for heating and a positive load for cooling.

**Validation:** no catalogue comparison. The model solves the same refrigerant cycle as the ASHPB and
the ASHP, and the test suite runs it at representative operating points (:doc:`/validation/index`).

.. container:: model-navigation

   `Base usage`_
   `Inputs`_
   `Key results`_
   `Operating range`_
   `Common failures`_
   :doc:`Model theory </concepts/models/gshp>`
   :doc:`API reference </api/models/gshp>`

Base usage
==========

.. code-block:: python

   from tmhp import GroundSourceHeatPump

   gshp = GroundSourceHeatPump(
       N_1=1, N_2=1,
       H_b=150.0,
   )

   result = gshp.analyze_steady(
       Q_r_iu=-3_000, T0=7, T_a_room=20
   )
   print(result["failure_reason"], result["capacity_clamped"])
   print(f"Delivered {result['Q_ref_iu [W]']:.0f} W")
   print(f"System COP {result['cop_sys [-]']:.2f}")

Inputs
======

* ``Q_r_iu`` is negative for heating, positive for cooling and zero for
  off. ``T_a_room`` is room air temperature in °C.
* ``T0`` sets the reference (dead-state) temperature in °C for exergy and for
  the reported air energy flows; it does not change ``cop_sys`` or ``E_tot``. The ground starts at ``Ts``
  (16 °C by default). Pass ``T_bhe_wall`` to prescribe the borehole
  wall temperature for this snapshot.
* ``N_1`` and ``N_2`` count boreholes along each axis. ``H_b`` is the
  depth of each borehole in metres.

Key results
===========

This point delivers 3,000 W (``Q_ref_iu [W]``) with a system COP of
5.87. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes the indoor fan and the loop pump.
In a dynamic run, follow the fluid leaving the borehole in
``T_bhe_f_out [°C]`` and the pump power in ``E_pmp [W]``.

See :doc:`/results/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

Operating range
===============

.. chart:: operating-map
   :data: operating-map-gshp
   :name: gshp-operating-map
   :alt: The duties the default 4 kW GSHP runs at, over the temperature of the liquid that arrives from the borefield, for heating a 20 °C room and for cooling a 27 °C room. In heating the smallest duty rises from 1.1 kW at 0 °C to 1.8 kW at 20 °C and the largest from 7.1 to 7.3 kW. In colder liquid the freezing limit lowers the largest duty, to 4.0 kW at −5 °C.

   Steady results of the default 4 kW machine, over the temperature of the liquid that arrives from
   the borefield. The line is the largest duty, with the limit that holds it; select its name for
   the way past it. The dotted line is the nameplate duty.

A request above the line is reduced to a duty that runs, and one below the coloured area leaves the
unit off. For a machine of your own, ``operating_range()`` solves the
:doc:`standard test conditions </tutorials/standard-conditions>`.

Common failures
===============

``source_fluid_freezing`` means the loop fluid would fall below its
operating limit. Check the :ref:`fluid choice <source-fluid>` and
:doc:`/concepts/shared/ground-flow` settings. If ``capacity_clamped`` is ``"max"``,
read ``Q_unmet [W]`` for the shortfall.

See :doc:`/results/failure-reasons` for other limits.

.. _gshp-api:

API reference
=============

See :doc:`GSHP classes and methods </api/models/gshp>`
for parameters, defaults and return types.

See :doc:`/concepts/shared/ground-flow` for opt-in flow-dependent component physics, optimal pump
control, source boundaries, and feasibility diagnostics.

For a complete schedule, see :doc:`/tutorials/heat-and-cool-a-room`.
For the equations and assumptions, see :doc:`/concepts/models/gshp`.
