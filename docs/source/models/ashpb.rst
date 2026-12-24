====================================
Air-source heat pump boiler (ASHPB)
====================================

.. |ashpb| raw:: html

   <span class="glossary" data-term="ashpb">ASHPB</span>

Use the |ashpb| (air-to-water) to heat a domestic hot-water tank from
outdoor air. This is the model used in the
:doc:`quick start </getting-started/quickstart>`.

**Validation:** compared with the catalogues of 10 units, with the library's defaults: COP MAPE
6.4 %, bias +1.2 %, 145 of 153 points evaluated (:doc:`/validation/ashpb-parity`).

.. container:: model-navigation

   `Base usage`_
   `Inputs`_
   `Key results`_
   `Operating range`_
   `Common failures`_
   :doc:`Model theory </concepts/models/ashpb>`
   :doc:`API reference </api/models/ashpb>`

Base usage
==========

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   ashpb = AirSourceHeatPumpBoiler()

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
2.95. The model reports ``failure_reason == "none"`` and
``capacity_clamped is None``. Read ``E_tot [W]`` for electrical power.
The electrical input includes the outdoor fan. In dynamic results,
read ``runtime_fraction [-]`` for the share of each step the compressor
ran and ``Q_dhw_unmet [W]`` for a hot-water shortfall.

See :doc:`/results/result-keys` for units and
:ref:`the seven refrigerant states <first-cycle-states>` for cycle details.

Operating range
===============

.. chart:: operating-map
   :data: operating-map-ashpb
   :name: ashpb-operating-map
   :alt: The duties the default ASHPB runs at over the outdoor temperature, with a switch for the tank temperature. Against a 50 °C tank the smallest duty rises from 1.9 kW at −15 °C to 8.1 kW at 35 °C, and the largest from 15.7 kW to over 40 kW. Requests below the smallest duty are off.

   Steady results of the default 15 kW machine. The line is the largest duty, with the limit that
   holds it; select its name for the way past it. The step at 5 °C is the frost correction, which
   applies from there down. The dotted line is the nameplate duty.

A request above the line is reduced to a duty that runs, but one far above it can leave the machine off
(:ref:`capacity-binding`). One below the coloured area is off in steady state. A dynamic run does not
meet that case: the tank takes up what the compressor delivers, and the thermostat switches it. For a
machine of your own, ``operating_range()`` solves the
:doc:`standard test conditions </tutorials/standard-conditions>`.

Common failures
===============

With R32 or R410A the controller lowers the tank limits from 60–65 °C
to about 53–58 °C and says so in an
:ref:`OperatingLimitWarning <first-cycle-warning>`. If ``failure_reason``
is ``condensing_temp_above_max``, check the tank temperature and the
compressor's condensing limit.

See :doc:`/results/failure-reasons` for other limits.

.. _ashpb-api:

API reference
=============

See :doc:`ASHPB classes and methods </api/models/ashpb>`
for parameters, defaults and return types.

For a complete schedule, see :doc:`Simulate a day of hot water use </tutorials/realistic-dynamic-simulation>` and :ref:`Preheat mains water with a solar collector <solar-preheat-example>`.
For the equations and assumptions, see :doc:`/concepts/models/ashpb`.
