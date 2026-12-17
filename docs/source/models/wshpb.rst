=====================================
Water-source heat pump boiler (WSHPB)
=====================================

.. |wshpb| raw:: html

   <span class="glossary" data-term="wshpb">WSHPB</span>

Use a water-source boiler to heat a domestic hot-water tank when the
source water temperature comes from a measurement or another simulation.

.. container:: model-navigation

   `Overview`_
   `Base usage`_
   `Physics <Source-side mechanics_>`__
   `API reference`_
   :doc:`Result keys </concepts/result-keys>`

Overview
========

``WaterSourceHeatPumpBoiler`` (|wshpb|) uses a prescribed water-loop
inlet temperature in °C. Set ``Q_ref_tank`` to the heat rate requested
by the tank in watts.

Base usage
==========

.. code-block:: python

   from tmhp import WaterSourceHeatPumpBoiler

   wshpb = WaterSourceHeatPumpBoiler(ref="R134a")

   result = wshpb.analyze_steady(
       T_tank_w=55.0,
       T_source=15.0,     # water-loop inlet [°C]
       Q_ref_tank=8_000,
   )
   t1 = result["T_ref_cmp_in [°C]"]
   t2 = result["T_ref_cmp_out [°C]"]
   cop = result["cop_sys [-]"]
   print(f"1 Suction {t1:.2f} °C")
   print(f"2 Discharge {t2:.2f} °C")
   print(f"System COP {cop:.2f}")

The quick start shows how to print :ref:`all seven refrigerant states <first-cycle-states>` from the same result.

Default sizing
==============

As for :doc:`gshpb`, ``hp_capacity`` (default 8 kW) and the refrigerant are
enough: a plate condenser with circulating water at
``m_dot_w_rated = hp_capacity / (c_w · 5 K)`` whose ``UA_tank_hx`` reproduces
a 2.01 K leaving-end approach, a source exchanger ``UA_water`` that reproduces
the 3.47 K leaving-end approach of coaxial evaporators at the rated source
flow (:doc:`/validation/defaults`, *Heat-exchanger conductance*), source-loop
flow ``dV_b_f_lpm = 0.75 × hp_capacity / (ρ c · 3 K)`` (3.58 L/min
per kW) and ``E_pmp = 75 W/ton × hp_capacity`` (21.3 W per kW). The rated cycle
is then the same at every capacity (W10/W35: COP of the cycle 5.24 with the
default refrigerant, R290, and the default compressor maps). The submerged source-water coil is ``H_b``
metres long: with none of ``N_1``, ``N_2``, ``H_b`` given it is 200 m, or as
long as the rated source-side heat (``0.75 × hp_capacity``) needs at 50 W/m.
Values you pass are used as given; the constructor warns (``UserWarning``) for
a coil above 80 W/m, a laminar default flow, and a ``T_tank_w_upper_bound``
whose condensing temperature (set point + ``hp_capacity / K_tank_hx``) is at
or above the refrigerant's critical temperature. The condensing limit of the
compressor envelope (``T_cond_max``) acts as in :doc:`gshpb`: an upper set
point above the tank temperature it allows at the nameplate duty is capped
there with a ``UserWarning``, and ``analyze_steady`` against a hotter tank
returns a reduced duty (``capacity_binding == "condensing_temperature"``) or
the off state with ``failure_reason == "condensing_temp_above_max"``.
``condensing_limit_control="reduce_duty"`` (default ``"stop"``) lets a dynamic
run charge on past that cut-out at the duty the limit leaves, as an inverter
unit does, down to the smallest continuous duty; the set points are then
capped where that duty meets the limit, evaluated with the source water at
``Ts`` (:ref:`operating-limits reference <reduced-duty-charging>`). That
applies where the condensing limit governs the stretch from the cut-out to
that stop, which is checked once per source-water temperature with three
cycles (the default unit qualifies from 6 to 30 °C, the warmest tried). The
three cycles sample the stretch -- its two ends and its middle. A step also
checks its own cycle, at the mean of its own stretch, so where another limit
acts only between the three sampled tank temperatures some steps are withheld
(``reduced_duty_withheld == "cycle"``) and others are not, by where their
cycle lands, and the charge depends on the step size: a unit built for the
purpose (``T_dis_max = 92.408 °C`` and an efficiency that dips around
35 rev/s, source water 16 °C, one hour from 68.95 °C) delivers 0.4835 kWh
with 60 s steps, 34 of them withheld, and 0.4605 kWh with 600 s and 3600 s
steps (:ref:`reference <reduced-duty-charging>`). With colder source water
the freezing limit leaves less than the condensing limit at the cut-out (3.1
against 8 kW at 4 °C), and reduced-duty charging is withheld: the step is
solved exactly as ``"stop"`` solves it -- the compressor stops at the cut-out
of 68.0 °C and stays off above it while the call stands -- with
``reduced_duty_fraction [-]`` 0 and ``reduced_duty_withheld ==
"source_fluid_freezing"`` on the rows in which the cut-out acted.

The cycle closures are those of :doc:`gshpb`: the suction superheat is capped
at the evaporator approach less ``dT_hx_min``, and on a compressor speed bound
the tank heat exchanger is solved against the heat actually delivered
(``dT_ref_tank [K]``, ``tank_hx_residual [W]``).

``analyze_steady`` answers a request without an operating point with the
unit off, exactly as :doc:`gshpb` does (:ref:`boiler-steady-min-capacity`):
where the compressor at ``rps_min`` delivers more than the request, the off
row with ``failure_reason == "compressor_min_speed"``, ``capacity_clamped ==
"min"`` and that minimum-speed heat in ``Q_min [W]``, a diagnostic. The
default machine at 10 °C source water and a 35 °C tank delivers 2.78 kW at
its minimum speed, so a 400 W request is not run. In a dynamic run the tank
thermostat switches the compressor, which runs at ``hp_capacity`` for part of
a step.

Loop liquid and its freezing limit
==================================

``source_fluid`` is the liquid circulating between the heat pump and the coil
in the source water: ``"water"`` (default) or an antifreeze mixture such as
``"MPG-25%"``. The rule is that of :ref:`source-fluid` on the GSHPB page: the
loop liquid is never colder than its freezing point plus 3 K, i.e. 3 °C for
water. With the default 3 K loop temperature difference a water loop therefore
delivers its full duty down to about 6 °C entering the heat pump; below that
the duty is reduced to keep the leaving water at 3 °C
(``capacity_binding == "source_fluid_freezing"``), and a loop entering below
3 °C does not run (``failure_reason == "source_fluid_freezing"``). The W10/W35
rating point (leaving at 7 °C) is unaffected. For winter surface water near
0 °C fill the coil with a mixture:

.. code-block:: python

   wshpb = WaterSourceHeatPumpBoiler(source_fluid="MPG-25%")   # limit -6.8 °C
   wshpb.analyze_steady(T_tank_w=45, T_source=1.0, Q_ref_tank=8_000)

Dynamic operation
=================

``analyze_dynamic`` follows the tank thermostat (``T_tank_w_lower_bound``
/ ``T_tank_w_upper_bound``, 55 / 65 °C) inside each step: a step reports
the fraction of it the compressor ran (``runtime_fraction [-]``), its
starts (``hp_starts [-]``), and heat, power and source-water heat averaged
over the step. ``min_on_time_s`` / ``min_off_time_s`` (default 0) hold
the compressor to a minimum run and rest time. See
:ref:`time-step-and-thermostat`.

``T_source_w_schedule`` is the source-water temperature of each step (default:
the constructor's ``Ts`` at every step); the row reports it as ``Ts [°C]`` and
``T_bhe [°C]``. The cycle of a step is solved against the fluid the coil
returns while it carries that step's own extraction from that step's water, so
in every running row ``T_ref_evap_sat < T_bhe_f_out_running < Ts``. (Earlier
releases fed the evaporator the previous step's fluid, and the first step the
constructor's ``Ts``.) An off row has no refrigerant state: the cycle
state-point columns are NaN.


Source-side mechanics
=====================

A single ε-NTU heat exchanger between the refrigerant evaporator
and the source-side water loop. No borehole transient — in
``analyze_steady`` the loop inlet temperature is whatever the user
supplies (``T_source``).

In ``analyze_dynamic`` the loop runs through a coil submerged in the source
water. A pipe of length ``H_b`` and per-length resistance ``R_b`` in water of
uniform temperature is a single-stream heat exchanger,
``Q = ε ṁc (T_water − T_in)`` with ``ε = 1 − exp(−H_b / (R_b ṁc))``, so the
fluid returns at ``T_in + Q / ṁc`` and never warmer than the water it takes
heat from (0.4 K below it for the default 8 kW machine, ``NTU`` 2.2).

Sink-side mechanics
===================

Shared DHW tank sink with an implicit per-step energy balance.

Every step reports the hot-water service: ``Q_dhw_request [W]`` is the
scheduled draw at the set point ``T_mix_w_out`` counted from the mains
temperature, ``Q_dhw_unmet [W]`` the part not delivered because the water
left the mixing valve below the set point (the tank was colder than it) or
a level-varying tank cut the draw. ``analyze_dynamic`` warns once
(``tmhp.dhw.DHWUnmetWarning``) when a run leaves demand unmet; see
:ref:`hot-water-service` for the run totals.

A step on which the thermostat called but the compressor could not run (an
off row with a ``failure_reason``), or ran below the nameplate duty
(``capacity_clamped == "max"``), is not reported while the run goes on.
``analyze_dynamic`` ends with one ``tmhp.OperatingLimitWarning`` that counts
such steps by limit and says what they did to the tank, and the same totals
are in ``df.attrs["operating_limits"]``; ``analyze_steady`` warns once about a
point that does not run or runs reduced (:ref:`operating-limit-warning`).

A tank whose level varies (``tank_always_full=False`` or
``prevent_simultaneous_flow``) follows the rules of the air-source boiler
(:doc:`ashpb`, Sink-side mechanics): the draw stops at ``TANK_LEVEL_MIN``,
the make-up at full, the reported level and tank flows are the ones the
step's energy balance was solved with, and the demand the tank could not
supply is ``dV_mix_w_out_unmet [m3/s]``. Such a run starts with
``tank_level_init`` of at least ``TANK_LEVEL_MIN``.

.. _wshpb-api:

API reference
=============

.. automodule:: tmhp.water_source_heat_pump_boiler
    :members:
    :undoc-members:
    :show-inheritance:
