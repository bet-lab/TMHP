.. rst-class:: model-theory

============
GSHPB theory
============

.. |gshpb| raw:: html

   <span class="glossary" data-term="gshpb">GSHPB</span>

For a working example and the main inputs, see the :doc:`GSHPB guide </models/gshpb>`.

Overview
========

|gshpb| solves the closed refrigerant cycle against a borehole heat
exchanger characterised by a precomputed **g-function**. The class is
:class:`tmhp.GroundSourceHeatPumpBoiler`. Composed variants
extend it the same way ASHPB's do:

- :class:`tmhp.GSHPB_STC_preheat`
- :class:`tmhp.GSHPB_STC_tank`
- :class:`tmhp.GSHPB_STC_ground`
- :class:`tmhp.GSHPB_STC_routed`
- :class:`tmhp.GSHPB_PV_ESS`

The base class and all variants report ``E_tot [W]`` as the whole electric
draw: compressor ``E_cmp`` + source-loop pump ``E_pmp`` + the collector-loop
pump ``E_stc_pump`` (tank, ground, routed; the mains-driven preheat has none)
+ the UV lamp ``E_uv`` (the base class and ``GSHPB_PV_ESS`` with ``uv=``; the
STC variants do not simulate a ``uv=`` lamp and refuse one). The
lamp is counted once: ``GSHPB_PV_ESS`` routes the base class's ``E_tot``.
A model run twice with the same inputs gives the same result.

The collector, its irradiance inputs (direct-normal ``I_DN`` and
diffuse-horizontal ``I_dH``, transposed to the collector plane with the sun
position from ``latitude``/``longitude``/``utc_offset_h``/``start_time``), the
loop controller with its storage high limit and the preheat circuit are the
same as for the ASHPB variants — see :doc:`/concepts/shared/subsystems`,
"Solar inputs and the collector model". The STC scenario logic is shared by both families
(``tmhp._stc_scenarios``).

.. _gshpb-defaults:

Default sizing
==============

``hp_capacity`` (default 8 kW) and the refrigerant set the component
sizes. The constructor uses :doc:`B0/W55 </concepts/shared/compressor>` to solve
the rated compressor speed. At the default flow the plate condenser
takes in water at 50 °C and delivers it at 55 °C.

For a lower-temperature example, the B0/W35 row of ``operating_range()``
uses 30 °C entering water and 35 °C leaving water. With the default R290
machine the condensing temperature is 2.0 K above the water outlet, the
evaporating temperature is −6.6 °C and the cycle COP is 4.04. The loop
liquid leaves the heat pump at about −3 °C. This point requires an
antifreeze such as the default 25 % ethylene glycol (see :ref:`source-fluid`).

.. list-table::
    :header-rows: 1
    :widths: 26 34 40

    * - Argument
      - Default
      - Rule
    * - ``m_dot_w_rated``
      - ``hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated`` 5 K
      - Circulation flow through the plate condenser (the EN 14511 30/35 °C
        rating). ``0`` selects a coil without circulating water, whose
        ``UA_tank_hx`` you give.
    * - ``UA_tank_hx``
      - Leaving-end approach 2.01 K [W/K]
      - Plate condenser at the rated circulation flow, the tank water entering
        it: the effective conductance that reproduces the approach of the
        plate condensers of ASHPB (air-to-water) units.
    * - ``UA_ground``
      - Leaving-end approach 3.47 K [W/K]
      - Fluid-to-refrigerant evaporator at the rated loop flow, sized for the
        heat it absorbs per watt of heating nameplate: the approach of the
        coaxial evaporators of water-to-air units
        (:doc:`/validation/defaults`, *Heat-exchanger conductance*).
    * - ``ground_flow_ref_lpm``
      - ``0.75 × hp_capacity / (ρ c · 3 K)``
      - Rated source-side heat at a 3 K loop temperature difference:
        ``ρ c`` is that of ``source_fluid``: 3.84 L/min per kW of the default
        25 % ethylene glycol (30.8 L/min at 8 kW), 3.58 of water, shared evenly
        by the boreholes.
    * - ``E_pmp``
      - ``75 W/ton × hp_capacity``
      - Upper bound of ASHRAE ground-loop pumping grade B, 21.3 W per kW
        (171 W at 8 kW). Used when the hydraulic pump model
        (``hydraulic_pump``) is off; it enters ``cop_sys`` in full and warms
        the fluid entering the evaporator.
    * - ``N_1``, ``N_2``, ``H_b``
      - 200 m boreholes on a near-square grid
      - With none of the three given, boreholes are added until the rated
        source-side heat (``0.75 × hp_capacity``) is at most 50 W per metre:
        one borehole up to 13.3 kW, 2 at 14 kW, 2 × 2 at 30 kW, 3 × 3 at
        100 kW.

A value you pass is used as given; the older names some of these arguments
had are listed under :ref:`Deprecated arguments <api-gshpb-deprecated-arguments>`.
The constructor warns (``UserWarning``) when

- a field you describe carries more than 80 W/m at the rated point;
- the default flow is laminar in the U-tubes (``Re < 2300``, e.g. many
  boreholes on a small machine, or a viscous antifreeze mixture);
- ``T_tank_w_upper_bound`` plus the tank heat-exchanger approach
  (``hp_capacity / K_tank_hx``, with ``K_tank_hx`` the heat the exchanger
  carries per kelvin of condensing temperature above the tank water) is at or
  above the refrigerant's critical
  temperature: no cycle exists there, so the tank could not reach the set
  point.

The compressor envelope also ends at a condensing pressure (``T_cond_max``,
by refrigerant: R410A, R32, R407C 65 °C; R290 75 °C; R134a 80 °C; see
:doc:`/results/operating-limits`). The cycle condenses at the
tank temperature plus the tank heat-exchanger approach, so the highest tank
temperature the machine heats at its nameplate duty is ``T_cond_max`` less
``hp_capacity / K_tank_hx``. A ``T_tank_w_upper_bound`` above that cut-out
is capped at it (``UserWarning``; ``T_tank_w_setpoints_requested`` keeps the
values asked for), and the thermostat stops the heat pump there. That is
``condensing_limit_control="stop"``, the default: a fixed-speed unit, or a
controller that ends the charge on its high-pressure protection. With
``"reduce_duty"`` (an inverter unit) a dynamic run of the lumped tank charges
on past the cut-out at the duty the limit leaves, ``K_tank_hx (T_reach − T)``,
down to the smallest continuous duty; the set points are capped where that
duty meets the limit, evaluated with the fluid from the ground at ``Ts``, and
each step applies the stop of the ground as it finds it. The tank's approach
to the limit is solved inside the step: one hour from 50 °C with set points
70–72 °C ends within 0.03 K, 0.05 % of heat and 0.6 % of electricity with
60 s, 600 s and 3600 s steps (see
:ref:`Charging at the condensing limit <reduced-duty-charging>` for where that
stops holding, a tank that loses much heat; rows carry
``reduced_duty_fraction [-]``). It applies where the condensing limit governs
the stretch from the cut-out to that stop, which every step that gets there
checks with three cycles against the ground as it finds it (the default unit
qualifies with undisturbed ground from 3 to 20 °C, the range tried). The
three cycles sample the stretch; a step also checks its own cycle at the mean
of its own stretch, so a limit that acts only between the three sampled tank
temperatures withholds some steps and not others, and the charge then depends
on the step size (:ref:`Charging at the condensing limit <reduced-duty-charging>` has a measured case). Where
another limit does -- the ground loop's freezing limit with a cold field -- reduced-duty
charging is withheld: the step is solved exactly as ``"stop"`` solves it, and
``reduced_duty_withheld`` names the limit (``"source_fluid_freezing"``). The
multi-node tanks keep the stop: their coil has its own cut-out, at which the
compressor already holds its water (below), and the constructor refuses the
combination.
``analyze_steady`` against a hotter tank returns the duty that condenses on
the limit (``capacity_clamped == "max"``, ``capacity_binding ==
"condensing_temperature"``), or the off state with
``failure_reason == "condensing_temp_above_max"`` when no duty fits. A 65 °C
set point is inside the envelope of R290 and R134a. For the other refrigerants
the stop temperature is ``T_cond_max`` less the approach ``hp_capacity /
K_tank_hx`` (7.0 K for the default machine): 57.9 °C for R410A, 58.0 °C for
R32 and 54.2 °C for R407C, whose lower bound then moves from 55 to 44.2 °C
(it stays 10 K below the upper one). This is why the default refrigerant is
R290: the default machine charges its tank to the default 65 °C set point
condensing at 72.0 °C at the nameplate duty, 3.0 K inside the 75 °C limit.
With ``ref="R410A"`` give ``T_tank_w_upper_bound=57`` or lower; 60 is cut back
to 57.9 °C with an ``OperatingLimitWarning``.

Cycle closures
==============

Two relations hold in every running result (``analyze_steady`` and each
``analyze_dynamic`` row).

- **Suction superheat.** The gas leaves the evaporator no hotter than the
  entering ground fluid: the superheat is ``dT_superheat`` or the evaporator
  approach less ``dT_hx_min``, whichever is smaller (the same cap as ASHPB).
- **Tank heat exchanger on a speed bound.** When the request is below what the
  compressor delivers at ``rps_min`` (``capacity_clamped == "min"``) or above
  its ``rps_max`` duty (``"max"``), the condensing temperature is solved from
  the heat actually delivered, ``Q_ref_tank = K_tank_hx × dT_ref_tank``, not
  from the request. ``dT_ref_tank [K]`` is the approach the cycle ran at and
  ``tank_hx_residual [W]`` the remaining imbalance (zero unless the closure
  could not be bracketed, as on the pressure-ratio floor). On the speed floor
  the running machine does not depend on the request.

The evaporator approach is searched between 1 and 20 K and, when the heat
exchanger already carries the duty at 1 K (a compressor at low speed against
an evaporator sized for the full capacity), down to 0.05 K.

Loop liquid
===========

The loop runs on 25 % ethylene glycol by default and may cool down to −8 °C. Near this limit the
machine delivers less heat, and then stops.
:doc:`/concepts/shared/loop-liquid` shows where that happens for each liquid.

.. _boiler-steady-min-capacity:

Steady state: a request without an operating point
==================================================

A request without an operating point is not run, as in :doc:`ashp` and
:doc:`gshp` (:mod:`tmhp.min_capacity`). With the source flow and the tank
temperature given, the operating point of a request is the one approach at
which the source heat exchanger carries it; where the compressor needs less
than ``rps_min`` there, it delivers more than the request, and
``analyze_steady`` returns the off row of the point — no heat, no power (the
loop pump is off with the compressor), NaN COP — with ``failure_reason ==
"compressor_min_speed"``, ``capacity_clamped == "min"``, ``Q_request [W]`` the
request against a ``Q_ref_tank [W]`` of zero, and the heat of that
minimum-speed point in ``Q_min [W]``, a diagnostic (NaN on every other row).

The default machine (8 kW, R290) at a 0 °C source and a 35 °C tank delivers
2.12 kW at its minimum speed: a 400 W or a 1 kW request is not run.

A dynamic run uses the tank thermostat: it switches the compressor, which
runs at ``hp_capacity`` — not at its minimum speed — for ``runtime_fraction
[-]`` of a step, and the row is the step mean (next section). No standby power
is added to the off time.

Dynamic operation
=================

``analyze_dynamic`` follows the tank thermostat (``T_tank_w_lower_bound``
/ ``T_tank_w_upper_bound``, 55 / 65 °C) inside each step: a step reports
the fraction of it the compressor ran (``runtime_fraction [-]``), its
starts (``hp_starts [-]``), and heat, power and ground heat averaged
over the step. ``min_on_time_s`` / ``min_off_time_s`` (default 0) hold
the compressor to a minimum run and rest time. See
:ref:`time-step-and-thermostat`.

On a step the compressor runs only part of, loads are kept by source: the
compressor extracts only while it runs, a solar collector charging the
ground (``GSHPB_STC_ground``, ``GSHPB_STC_routed``) injects for the whole
step. The ground history and the borehole wall take the step-average net
load (the ground's step-mean response). The reported fluid temperatures
``T_bhe_f*`` are step-time averages -- the borehole resistance and loop
temperature difference are linear in the load, so continuous in the run
fraction and equal to the injection-only state when the compressor does
not run. ``T_bhe_f*_running`` are the fluid while the compressor runs (its
running extraction net of the injection), which the evaporator's
source-side exergy uses. With the dynamic borehole (the default) they are
the mean over the run itself, from the borehole's response to the running
load over that part of the step, so they do not jump when the thermostat
switches inside a step (:doc:`/concepts/shared/ground-response`); ``T_bhe`` is the physical
borehole wall.

The cycle of a step is solved against that running fluid of the *same*
step: the borehole's response to the step's own load, the borehole
resistance and the loop temperature difference are closed together with
the cycle (to 10\ :sup:`-4` K), so in every running row
``T_ref_evap_sat < T_bhe_f_out_running`` (and, with the steady borehole,
``T_bhe_f_out_running <= T_bhe_f_out``). A ground coupler
without ``preview_wall_temperature_rise`` cannot evaluate an uncommitted
load; with such a backend the cycle reads the previous step's outlet.

The constructor's ``dt_s`` (default 3600 s) is not the simulation step:
no result depends on it. The g-function is tabulated from a lag time of
one hour whatever ``dt_s`` is (shorter lags are interpolated linearly from
zero). Pass the simulation step to ``analyze_dynamic``. Hourly steps keep the tank
within its bounds, but they average hot-water draws over the hour; use
10–15 min steps or shorter when the draw profile matters.


Source-side mechanics
=====================

For the GSHPB and the GSHP, the source-side dynamics are encoded in a
**g-function** — the drop of the borehole-wall temperature for each W/m
of steady extraction [m·K/W], over the time since it started. TMHP precomputes the
g-function once via
`pygfunction <https://github.com/MassimoCimmino/pygfunction>`_ and
interpolates it during the simulation, so the per-step cost stays
constant whether the field is one borehole or a hundred.

The precomputed grid covers ``1.5 × t_max_s`` (default one year). A longer
simulation does not extrapolate it: the g-function is recomputed by
pygfunction to cover the requested time (about 0.2 s for a 10 × 10 field), so
a multi-year run gives the same ground temperatures whatever ``t_max_s`` was.
Each step ``n`` reports the borehole-wall and fluid temperatures averaged over
``[t_n, t_n + dt]``, including the response to that step's own load; with an
hourly load history the hourly means are the same for ``dt`` = 60, 600 or
3600 s. Below one hour the g-function alone is the straight line from zero to
its one-hour value and a borehole resistance has no heat capacity, which
would move the source temperature by 3 to 5 K at every start and stop. The
models therefore add, by default and from the inputs they already have, the
heat capacity of fluid, pipe and grout, the short-time wall response and the
fluid transit through the U-tube (``borehole_dynamics``; ``False`` gives the
steady borehole, and ``model.borehole_dynamics`` says which one is in use).
A compressor that runs for part of a step sees the fluid of its own run, so
its source temperature is continuous through thermostat switching. Bore
fields other than a rectangular grid are set up with :mod:`tmhp.borefield`.
All of this is described in :doc:`/concepts/shared/ground-response`.

.. figure:: ../../_static/g_function_curve.svg
    :name: gshpb-g-function-figure
    :alt: g-function vs ln(t/t_s) for three rectangular borehole
        field geometries: 1×1, 2×2, and 4×4.
    :align: center
    :width: 100%

    The g-function of three rectangular borehole fields, multiplied by
    :math:`2 \pi k_s` to make it dimensionless, as it is usually plotted. The 1 × 1 field is the single-borehole baseline;
    2 × 2 and 4 × 4 diverge as borehole-to-borehole thermal
    interference accumulates over the multi-year horizon. Generated
    by ``scripts/visualization/g_function_curve.py``.

Sink-side mechanics
===================

The GSHPB heats the domestic hot-water tank of the other boilers:
:doc:`/concepts/shared/tank` describes its balance, the hot water a run
reports and a tank whose level varies. The base model can also resolve
layers of hot and cold water (``tank_model``,
:ref:`gshpb-tank-backends`).

Composed variants
=================

The tank-side variants are composed the same way as the ASHPB's
(:doc:`ashpb`), from the subsystems of :doc:`/concepts/shared/subsystems`.
The ground-side STC variants route collected solar heat into the borehole
field instead of, or in exclusive alternation with, the tank. For a day run through a GSHPB with a routed collector, and the keys
the variants add to the results, see :doc:`/models/solar-and-battery`.

.. tab-set::
   :class: composition-tabs

   .. tab-item:: Base

      The standalone GSHPB: borehole-field g-function source, R290 cycle,
      DHW tank charge.

      .. code-block:: python

         from tmhp import GroundSourceHeatPumpBoiler

         gshpb = GroundSourceHeatPumpBoiler(
             ref="R290",
             N_1=1, N_2=1,
             H_b=150.0,
         )
         result = gshpb.analyze_steady(
             T_tank_w=55.0,
             T_source=10.0,
             Q_ref_tank=8_000,
         )

   .. tab-item:: + STC preheat

      Adds a flat-plate STC that preheats mains water entering the
      tank. Reduces the tank-charge duty the heat pump has to deliver.

      .. code-block:: python

         from tmhp import GSHPB_STC_preheat
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_preheat(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + STC tank loop

      A pumped collector loop draws tank water, heats it and returns it,
      under a differential controller with a storage high limit
      (``T_stc_tank_max``, 85 °C).

      .. code-block:: python

         from tmhp import GSHPB_STC_tank
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_tank(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + STC ground

      STC injects collected heat into the borehole loop for seasonal
      ground charging; the DHW tank balance remains heat-pump-only.

      .. code-block:: python

         from tmhp import GSHPB_STC_ground
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_ground(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + STC routed

      A per-step router sends solar heat either to the tank or to the
      borehole field. The default policy serves a cold tank first, then
      charges the ground.

      .. code-block:: python

         from tmhp import GSHPB_STC_routed
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_routed(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + PV / ESS

      Photovoltaic generation + ESS preferentially feeds the
      compressor and auxiliaries.

      .. code-block:: python

         from tmhp import GSHPB_PV_ESS
         from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem

         model = GSHPB_PV_ESS(
             pv=PhotovoltaicSystem(),
             ess=EnergyStorageSystem(),
             ref="R290",
             N_1=1, N_2=1, H_b=150.0,
         )

The solar preheat circuit
-------------------------

:class:`~tmhp.GSHPB_STC_preheat` heats the incoming mains water before it enters the tank.

The solar tank loop
-------------------

:class:`~tmhp.GSHPB_STC_tank` circulates water through a solar collector to heat the tank.

.. _stc-to-ground-loop:

Solar heat to the ground loop
-----------------------------

Besides ``Q_solar_ground`` the result carries the collector columns of the tank
variant (``Q_sol_stc``, ``Q_stc_w_in``, ``Q_stc_w_out``, ``Q_stc_pump_w_out``,
``Q_l_stc``, ``T_stc_*``, ``dV_stc``, ``E_stc_pump``), so the collector balance
``Q_sol_stc = (Q_stc_w_out - Q_stc_w_in) + Q_l_stc`` and
``Q_stc_w_out - Q_stc_w_in = Q_solar_ground`` can be checked step by step.
The loop runs inside the ``preheat_start_hour``–``preheat_end_hour`` window
when the collector controller allows it. A stopped loop starts when the idle
collector is at least ``dT_stc_on`` (6 K) above the borehole wall and the
water it would return at least ``dT_stc_off`` (2 K) above it; a running loop
goes on while its outlet stays ``dT_stc_off`` above the wall. In both cases
the heat has to exceed the pump's electricity. The freeze protection and the
stagnation lock-out described in :doc:`/concepts/shared/subsystems` apply
(``stc_freeze_protected [-]``, ``stc_stagnation_lockout [-]``): the loop does
not run while the idle collector is below ``T_stc_freeze`` or the borehole
wall is below 0 °C (the loop carries water; ``T_stc_freeze=None`` for an
antifreeze loop), and a collector that idled above ``T_stc_lockout`` while
the clock window was closed is not started until it has cooled.

See :class:`~tmhp.GSHPB_STC_ground` for the constructor parameters.

.. _stc-routed-between-tank-and-ground:

Solar heat routed between tank and ground
-----------------------------------------

The result carries the same collector columns as :class:`~tmhp.GSHPB_STC_tank`.
While the collector is active, every step closes
``Q_sol_stc = (Q_stc_w_out - Q_stc_w_in) + Q_l_stc`` and
``Q_stc_w_out - Q_stc_w_in = Q_solar_tank + Q_solar_ground`` (one of the two is
zero). On the tank route the collector is reported at the solved tank
temperature, i.e. the heat that entered the tank balance, and charging stops
at ``T_stc_tank_max`` within the step as in :class:`~tmhp.GSHPB_STC_tank`.
A router that returns ``"off"`` in strong sun leaves the collector idle: at
or above ``T_stc_lockout`` the loop is then locked out
(``stc_stagnation_lockout [-]``) and neither route runs until the collector
has cooled.

See :class:`~tmhp.GSHPB_STC_routed` for the constructor parameters.

Solar power and a battery
-------------------------

Routing and balances are the same as for :class:`~tmhp.ASHPB_PV_ESS` (see
:doc:`/concepts/shared/subsystems`): no grid export (surplus is ``E_dump``), every loss is a column
(``Q_l_ctrl``, ``Q_l_inv``, ``Q_l_ess``) and each step closes
``E_pv_out = Q_l_ctrl + E_pv_to_inv + E_ess_chg + E_dump`` and
``E_tot = E_inv_out + E_grid_import`` with ``E_tot = E_cmp + E_pmp + E_uv``.

See :class:`~tmhp.GSHPB_PV_ESS` for the constructor parameters.
