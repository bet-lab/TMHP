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
   `Common failures`_
   :doc:`Model theory </concepts/models/gshpb>`
   :doc:`API reference </api/models/gshpb>`

.. system-diagram:: gshpb

   The machine at the operating point of the example below. Tinted values are given, the others are what
   TMHP finds. Choose a part to see the arguments that set it and the results that describe it.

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
2.86. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes the ground-loop pump. In a dynamic run,
use ``T_bhe [°C]`` to follow the borehole wall and ``Q_dhw_unmet [W]``
to check the hot water delivered.

See :doc:`/results/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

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
