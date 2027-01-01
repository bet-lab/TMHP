======================================
Ground-source heat pump boiler (GSHPB)
======================================

.. |gshpb| raw:: html

   <span class="glossary" data-term="gshpb">GSHPB</span>

Use the |gshpb| to heat a domestic hot-water tank from a borehole field.
A dynamic run tracks how earlier loads change the borehole temperature.

**Validation:** no catalogue comparison. The model solves the same refrigerant cycle as the ASHPB and
the ASHP, and the test suite runs it at representative operating points (:doc:`/validation/index`).

.. container:: model-navigation

   `Base usage`_
   `Inputs`_
   `Key results`_
   `Operating range`_
   `Common failures`_
   :doc:`Model theory </concepts/models/gshpb>`
   :doc:`API reference </api/models/gshpb>`

Base usage
==========

.. code-block:: python

   from tmhp import GroundSourceHeatPumpBoiler

   gshpb = GroundSourceHeatPumpBoiler(
       N_1=1, N_2=1,      # single borehole
       H_b=150.0,         # depth [m]
   )

   result = gshpb.analyze_steady(
       T_tank_w=55.0,
       T_source=10.0,     # ground-loop fluid inlet [°C]
       Q_ref_tank=8_000,
   )
   print(result["failure_reason"], result["capacity_clamped"])
   print(f"Delivered {result['Q_ref_tank [W]']:.0f} W")
   print(f"System COP {result['cop_sys [-]']:.2f}")

Inputs
======

* ``T_source`` is the ground-loop fluid temperature in °C before the
  pump adds heat. ``T_tank_w`` is the tank temperature in °C.
* ``Q_ref_tank`` requests heat in watts. ``N_1``, ``N_2`` and ``H_b``
  describe one 150 m borehole here.
* Use the default mixed tank with subsystems. The pumped
  ``GSHPB_STC_tank`` collector loop returns water to that tank.
  Only the base boiler without subsystems supports an always-full
  ``tank_model="stratified"`` or ``"hybrid"`` tank.

Key results
===========

This point delivers 8,000 W (``Q_ref_tank [W]``) with a system COP of
2.85. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes the ground-loop pump. In a dynamic run,
use ``T_bhe [°C]`` to follow the borehole wall and ``Q_dhw_unmet [W]``
to check the hot water delivered.

See :doc:`/results/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

Operating range
===============

.. chart:: operating-map
   :data: operating-map-gshpb
   :name: gshpb-operating-map
   :alt: The duties the default 8 kW GSHPB runs at against a 50 °C tank, over the temperature of the liquid from the ground. The largest duty rises from 9.9 kW at −5 °C, where the freezing limit of the loop liquid holds it, to 13.4 kW at 0 °C and 19.1 kW at 20 °C, where the compressor is at its highest speed. The smallest rises from 1.7 kW at −5 °C to 3.3 kW at 20 °C. A switch gives other tank temperatures.

   Steady results of the default 8 kW machine, over the temperature of the entering liquid
   (``T_source``). The line is the largest duty, with the limit that holds it; select its name for
   the way past it. The dotted line is the nameplate duty.

A request above the line is reduced to a duty that runs, but one far above it can leave the machine off
(:ref:`capacity-binding`). One below the coloured area is off in steady state. A dynamic run does not
meet that case: the tank takes up what the compressor delivers, and the thermostat switches it. For a
machine of your own, ``operating_range()`` solves the
:doc:`standard test conditions </tutorials/standard-conditions>`.

Common failures
===============

``source_fluid_freezing`` means the loop liquid would fall below its
operating limit. Check the :ref:`loop fluid <source-fluid>` and
:doc:`/concepts/shared/ground-flow` settings. A ``"max"`` clamp can indicate that a
smaller duty met the temperature limit.

See :doc:`/results/failure-reasons` for other limits.

.. _gshpb-api:

API reference
=============

See :doc:`GSHPB classes and methods </api/models/gshpb>`
for parameters, defaults and return types.

See :doc:`/concepts/shared/ground-flow` for opt-in flow-dependent component physics, optimal pump
control, source boundaries, and feasibility diagnostics.

For a complete schedule, see :doc:`/tutorials/hot-water-from-a-loop`.
For the equations and assumptions, see :doc:`/concepts/models/gshpb`.
