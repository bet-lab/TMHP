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
   `Operating range`_
   `Common failures`_
   :doc:`Model theory </concepts/models/wshpb>`
   :doc:`API reference </api/models/wshpb>`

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

Operating range
===============

.. chart:: operating-map
   :data: operating-map-wshpb
   :name: wshpb-operating-map
   :alt: The duties the default 8 kW WSHPB runs at against a 50 °C tank, over the temperature of the liquid from the coil. The largest duty is 5.7 kW at 5 °C, where the freezing limit of the loop liquid holds it, and rises from 16.4 kW at 10 °C to 22.7 kW at 30 °C, where the compressor is at its highest speed. The smallest rises from 2.2 to 4.2 kW. A switch gives other tank temperatures.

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
