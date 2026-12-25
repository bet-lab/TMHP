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
MAPE 8.5 %, bias −4.5 %, 360 of 360 points evaluated; 2 Fujitsu units rated to another standard
are shown but not scored (:doc:`/validation/ashp-parity`).

.. container:: model-navigation

   `Base usage`_
   `Inputs`_
   `Key results`_
   `Operating range`_
   `Common failures`_
   :doc:`Model theory </concepts/models/ashp>`
   :doc:`API reference </api/models/ashp>`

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
* ``RH_room`` is the relative humidity of the room as a fraction. It is read in
  cooling, where the indoor coil condenses water below the room's dew point.
  Without it the model uses 0.47, the humidity of the indoor air of the
  standard rating condition, 27 °C dry bulb and 19 °C wet bulb (EN 14511-2:2022,
  Table 4), at any room temperature. ``RH_room=0`` is a dry coil that removes
  sensible heat only (:ref:`ashp-wet-coil`).
* For a :ref:`sensible room load <ashp-sensible-request>`, set
  ``request_basis="sensible"``.

Key results
===========

This point delivers 3,000 W (``Q_ref_iu [W]``) with a system COP of
5.17. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes both fans. Check ``Q_unmet [W]`` for
any part of the load the unit could not serve.

See :doc:`/results/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

Operating range
===============

.. chart:: operating-map
   :data: operating-map-ashp
   :name: ashp-operating-map
   :alt: The heat the default 4 kW ASHP (air-to-air) runs at, over the outdoor temperature. In heating the largest heat rises from 4.5 kW at −15 °C to 7.6 kW at 10 °C, where the indoor coil limits it, and the smallest from 0.6 to 1.2 kW. In cooling the unit runs from about 1.2 kW to 8.5 kW at 25 °C and from 1.0 to 7.0 kW at 45 °C.

   Steady results of the default 4 kW unit. The line is the largest heat, with the limit that holds
   it; select its name for the way past it. The dotted line is the nameplate duty.

A request above the line is reduced to a duty that runs, and one below the coloured area leaves the
unit off. For a machine of your own, ``operating_range()`` solves the
:doc:`standard test conditions </tutorials/standard-conditions>`.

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
