=====================================
Water-source heat pump boiler (WSHPB)
=====================================

.. |wshpb| raw:: html

   <span class="glossary" data-term="wshpb">WSHPB</span>

Use the |wshpb| to heat a domestic hot-water tank when the
source water temperature comes from a measurement or another simulation.

**Validation:** no catalogue comparison. The model solves the same refrigerant cycle as the ASHPB and
the ASHP, and the test suite runs it at representative operating points (:doc:`/validation/index`).

.. container:: model-navigation

   `Base usage`_
   `Inputs`_
   `Key results`_
   `Common failures`_
   :doc:`Model theory </concepts/models/wshpb>`
   :doc:`API reference </api/models/wshpb>`

.. system-diagram:: wshpb

   The machine at the operating point of the example below. Tinted values are given, the others are what
   TMHP finds. Choose a part to see the arguments that set it and the results that describe it.

Base usage
==========

.. code-block:: python

   from tmhp import WaterSourceHeatPumpBoiler

   wshpb = WaterSourceHeatPumpBoiler()

   result = wshpb.analyze_steady(
       T_tank_w=55.0,
       T_source=15.0,     # water-loop inlet [°C]
       Q_ref_tank=8_000,
   )
   print(result["failure_reason"], result["capacity_clamped"])
   print(f"Delivered {result['Q_ref_tank [W]']:.0f} W")
   print(f"System COP {result['cop_sys [-]']:.2f}")

Inputs
======

* ``T_source`` is the loop fluid temperature before the pump adds heat.
  ``T_tank_w`` is the tank temperature. Both are in °C.
* ``Q_ref_tank`` requests heat in watts.
* For a dynamic run, pass ``T_source_w_schedule`` in °C for the water
  around the submerged coil. The model calculates the circulating
  fluid temperature. Omitting this schedule uses ``Ts`` at each step.

Key results
===========

This point delivers 8,000 W (``Q_ref_tank [W]``) with a system COP of
3.21. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes the loop pump. In a dynamic run, check
``Ts [°C]`` for the source water temperature and ``Q_dhw_unmet [W]``
for the heat the draw schedule requested but did not receive.

See :doc:`/results/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

Common failures
===============

A water loop has a 3 °C lower operating limit. As it approaches the
limit, ``capacity_binding`` can report ``source_fluid_freezing``.
If no duty is feasible, ``failure_reason`` reports it and the unit
stays off. Check the source temperature and ``source_fluid``.

See :doc:`/results/failure-reasons` for other limits.

.. _wshpb-api:

API reference
=============

See :doc:`WSHPB classes and methods </api/models/wshpb>`
for parameters, defaults and return types.

For a complete schedule, see :doc:`/tutorials/hot-water-from-a-loop`.
For the equations and assumptions, see :doc:`/concepts/models/wshpb`.
