====================================
Air-source heat pump boiler (ASHPB)
====================================

.. |ashpb| raw:: html

   <span class="glossary" data-term="ashpb">ASHPB</span>

Use an air-source boiler to heat a domestic hot-water tank. This is the
model used in the :doc:`quick start </getting-started/quickstart>`.

.. container:: model-navigation

   `Base usage`_
   `Inputs`_
   `Key results`_
   `Common failures`_
   :doc:`Model theory </concepts/models/ashpb>`
   :doc:`API reference </api/models/ashpb>`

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
   print(result["failure_reason"], result["capacity_clamped"])
   print(f"Delivered {result['Q_ref_tank [W]']:.0f} W")
   print(f"System COP {result['cop_sys [-]']:.2f}")

Inputs
======

* ``T_tank_w`` is the tank water entering the condenser in °C. ``T0``
  is outdoor air temperature in °C.
* ``Q_ref_tank`` requests heat for the tank in watts. In a dynamic run,
  supply mixed-water demand in m³/s with ``dhw_usage_schedule``.
* ASHPB uses a mixed tank and has no ``tank_model`` argument. The
  ``ASHPB_STC_tank`` variant pumps water through a collector and
  returns it to this tank.

Key results
===========

This point delivers 8,000 W (``Q_ref_tank [W]``) with a system COP of
2.87. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes the outdoor fan. In dynamic results,
read ``runtime_fraction [-]`` for the share of each step the compressor
ran and ``Q_dhw_unmet [W]`` for a hot-water shortfall.

See :doc:`/concepts/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

Common failures
===============

The :ref:`R32 thermostat warning <first-cycle-warning>` is expected.
The controller lowers the requested tank limits from 60–65 °C to
about 53–58 °C. If ``failure_reason`` is ``condensing_temp_above_max``,
check the tank temperature and the compressor's condensing limit.

See :doc:`/concepts/failure-reason-semantics` for other limits.

.. _ashpb-api:

API reference
=============

See :doc:`air-source boiler classes and methods </api/models/ashpb>`
for parameters, defaults and return types.

For a complete schedule, see :doc:`24-hour hot-water simulation </tutorials/realistic-dynamic-simulation>` and :ref:`solar preheating <solar-preheat-example>`.
For the equations and assumptions, see :doc:`/concepts/models/ashpb`.
