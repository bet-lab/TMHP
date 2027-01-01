.. rst-class:: model-theory

============
WSHPB theory
============

.. |wshpb| raw:: html

   <span class="glossary" data-term="wshpb">WSHPB</span>

The |wshpb| heats a hot-water tank with heat from water whose temperature you give: a well, a lake, or
the loop of another simulation. It is the :doc:`ground-source boiler <gshpb>` with water in place of the
ground, and this page describes the differences. For a working example and the main inputs, see the
:doc:`WSHPB guide </models/wshpb>`.

Overview
========

A pump sends the loop liquid through a coil in the source water and through the evaporator. The keys
that begin with ``T_bhe`` belong to the coil: ``T_bhe_f_in [°C]`` is the liquid that enters it and
``T_bhe_f_out [°C]`` the liquid that leaves it for the evaporator.

.. list-table:: What differs from the ground-source boiler
    :name: wshpb-differences
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 26 37 37

    * -
      - WSHPB
      - GSHPB
    * - Source temperature
      - An input, for each step of a run
      - A result: the ground answers the load
    * - Heat taken before
      - Does not cool the water
      - Cools the ground, for hours and for years
    * - In the source
      - A submerged coil, 200 m or longer
      - Boreholes of 200 m
    * - Loop liquid
      - Water, down to 3 °C
      - 25 % ethylene glycol, down to −8 °C
    * - Loop flow
      - 3.58 L/min per kW
      - 3.84 L/min per kW
    * - Evaporator
      - ``LMTD_water_rated``, 6.5 K
      - ``LMTD_ground_rated``, 6.5 K
    * - Rating point
      - W10/W55
      - B0/W55
    * - Tank
      - Fully mixed
      - Fully mixed, or in layers
    * - Solar variants
      - None
      - Five

.. _wshpb-defaults:

Default sizing
==============

``hp_capacity`` (default 8 kW) and the refrigerant (default R290) set the component sizes by the
:ref:`rules of the GSHPB <gshpb-defaults>`, with the values of the table above. The constructor gives
the same warnings.

- **Coil.** With none of ``N_1``, ``N_2`` and ``H_b`` given, the pipe is 200 m long, or longer where
  the rated source heat (``0.75 × hp_capacity``) needs it at 50 W per metre: 450 m at 30 kW.
- **Flow.** ``dV_b_f_lpm`` is the flow that the rated source heat cools by 3 K.
- **Compressor.** Its speed is solved at :doc:`W10/W55 </concepts/shared/compressor>`, with water at
  50 °C entering the condenser and at 55 °C leaving it. At W10/W35 the default machine has a cycle COP
  of 5.23.

Where the machine runs
======================

The :ref:`operating map <wshpb-operating-map>` shows the smallest and the largest duty of the default
machine over the temperature of the entering liquid. ``analyze_steady`` does not run a request below the
smallest: with liquid at 10 °C and a 35 °C tank the default machine delivers 2.69 kW at its lowest speed,
which the off row gives in ``Q_min [W]``. How such a row reads, and why a dynamic run does not meet the
case, is the same as for the GSHPB (:ref:`boiler-steady-min-capacity`).

Against a hot tank the largest duty is the one the :ref:`condensing limit <condensing-limit>` leaves. A
dynamic run charges on at this duty (:ref:`Charging at the condensing limit <reduced-duty-charging>`),
and the constructor caps the set points at the end of that charge for one source temperature: that of
``Ts``, also when you pass a schedule.

With ``Ts`` at 5 °C or colder the freezing limit of the loop water withholds the reduced duty, and the
cap is the *cut-out*, the tank temperature at which the nameplate duty meets the condensing limit. That
cap holds in the whole run, so for warmer water in ``T_source_w_schedule`` give a ``Ts`` typical of it.
The loop liquid is colder than the source water by the coil's approach. With ``Ts`` from 5.30 to 5.57 °C
with R290, and from 5.63 to 5.95 °C with R32, the higher cap therefore stands although steps on water at
``Ts`` are withheld, and the tank is held at the cut-out.

Loop liquid and its freezing limit
==================================

The steep edge at the left of the :ref:`operating map <wshpb-operating-map>` is the limit of the water
in the loop, which may leave the evaporator at 3 °C at the coldest. It cools by about 3 K at full duty,
so the machine delivers its 8 kW down to about 6 °C. Below that it delivers less, and below about 4 °C
it does not run.

For water near 0 °C in winter, fill the coil with a mixture:

.. code-block:: python

   from tmhp import WaterSourceHeatPumpBoiler

   wshpb = WaterSourceHeatPumpBoiler(source_fluid="MPG-25%")          # down to −6.8 °C
   wshpb.analyze_steady(T_tank_w=45, T_source=1.0, Q_ref_tank=8_000)  # 8.0 kW

:doc:`/concepts/shared/loop-liquid` compares the liquids and lists what a row says at the limit.

Source-side mechanics
=====================

The two methods take the source temperature at different places.

- ``analyze_steady`` takes the liquid that enters the heat pump (``T_source``). The coil is not
  computed.
- ``analyze_dynamic`` takes the water around the coil (``T_source_w_schedule``, or ``Ts``, 16 °C, at
  every step). The coil sets the temperature of the liquid, which returns 0.4 K colder than the water in the
  default machine at its rated duty.

The coil is a pipe of length ``H_b`` in water of one temperature:

``Q = ε ṁc (T_water − T_in)``, with ``ε = 1 − exp(−H_b / (R_b ṁc))``.

``R_b`` is its thermal resistance per metre. The liquid returns at ``T_in + Q / ṁc`` and never warmer
than the water it takes heat from. Neither the coil nor the water around it stores heat, so a step does
not depend on the one before.

Dynamic operation
=================

``analyze_dynamic`` follows the thermostat of the tank between 55 and 65 °C, and reports run time,
starts and averages as :doc:`the GSHPB does <gshpb>` (:ref:`time-step-and-thermostat`). ``Ts [°C]`` and
``T_bhe [°C]`` both give the water around the coil.

The cycle of a step is solved against the liquid that the coil returns while it carries the heat of the
same step. In every running row ``T_ref_evap_sat < T_bhe_f_out_running < Ts``.

Sink-side mechanics
===================

The tank is the fully mixed hot-water tank of all three boilers. :doc:`/concepts/shared/tank` describes
its balance, the hot water a run reports and a tank whose level varies.
