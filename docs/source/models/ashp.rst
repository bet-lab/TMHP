.. The page's title before it was shortened: saved links to it keep working.

.. _air-source-heat-pump-ashp-space-conditioning:

===========================
Air-source heat pump (ASHP)
===========================

.. |ashp| raw:: html

   <span class="glossary" data-term="ashp">ASHP</span>

|ashp| (air-to-air) heats or cools a room using outdoor air. Specify a negative load
for heating and a positive load for cooling.

**Validation:** compared with the catalogues of 5 Daikin units, with the library's defaults: COP
MAPE 10.1 %, bias −9.3 %, 360 of 360 points evaluated; 2 Fujitsu units rated to another standard
are shown but not scored (:doc:`/validation/ashp-parity`).

.. container:: model-navigation

   `Base usage`_
   `Inputs`_
   `Key results`_
   `Common failures`_
   :doc:`Model theory </concepts/models/ashp>`
   :doc:`API reference </api/models/ashp>`

.. system-diagram:: ashp ashp-cooling

   Heating shows the example below, cooling a 3 kW load in a 27 °C room at 35 °C outdoors. Tinted
   values are given, the others are what TMHP finds. Choose a part to see the arguments that set it and
   the results that describe it.

Base usage
==========

.. code-block:: python

   from tmhp import AirSourceHeatPump

   ashp = AirSourceHeatPump()

   result = ashp.analyze_steady(
       Q_r_iu=-3_000, T0=7, T_a_room=20
   )
   print(result["failure_reason"], result["capacity_clamped"])
   print(f"Delivered {result['Q_ref_iu [W]']:.0f} W")
   print(f"System COP {result['cop_sys [-]']:.2f}")

Inputs
======

* By default, ``Q_r_iu`` is the indoor coil load in watts. Use −3,000 for 3 kW of
  heating, +3,000 for 3 kW of cooling and zero for off.
* ``T0`` and ``T_a_room`` are outdoor and room air temperatures in °C.
* For a :ref:`sensible room load <ashp-sensible-request>`, set
  ``request_basis="sensible"``. Supply
  ``RH_room`` as a fraction for wet-coil cooling.

Key results
===========

This point delivers 3,000 W (``Q_ref_iu [W]``) with a system COP of
5.17. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes both fans. Check ``Q_unmet [W]`` for
any part of the load the unit could not serve.

See :doc:`/results/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

Common failures
===============

``compressor_min_speed`` means the requested load is too small for
continuous operation. Check ``Q_min [W]`` for the smallest duty the
search found. At high loads, check ``capacity_binding`` for the
constraint on output.

See :doc:`/results/failure-reasons` for other limits.

.. _ashp-api:

API reference
=============

See :doc:`ASHP classes and methods </api/models/ashp>`
for parameters, defaults and return types.

For a complete schedule, see :doc:`/tutorials/heat-and-cool-a-room`.
For the equations and assumptions, see :doc:`/concepts/models/ashp`.
