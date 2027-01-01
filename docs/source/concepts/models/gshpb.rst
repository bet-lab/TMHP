.. rst-class:: model-theory

============
GSHPB theory
============

.. |gshpb| raw:: html

   <span class="glossary" data-term="gshpb">GSHPB</span>

The |gshpb| heats a hot-water tank with heat from boreholes. Its capacity and its refrigerant set the
size of every other part. The ground answers each load with a lower temperature, so the source is a
result of the run and not an input, and the thermostat of the tank decides when the machine works.
For a working example and the main inputs, see the :doc:`GSHPB guide </models/gshpb>`.

Overview
========

A pump sends a liquid through the boreholes and the evaporator. The keys that begin with ``T_bhe``
belong to the borehole: ``T_bhe [°C]`` is its wall, ``T_bhe_f_in [°C]`` the liquid that enters it and
``T_bhe_f_out [°C]`` the liquid that leaves it for the evaporator.

``E_tot [W]`` is the whole electric draw: the compressor (``E_cmp [W]``) and the pump of the ground
loop (``E_pmp [W]``), with the pump of a collector loop (``E_stc_pump [W]``) and the UV lamp
(``E_uv [W]``) where the machine has them.

.. _gshpb-defaults:

Default sizing
==============

``hp_capacity`` (default 8 kW) and the refrigerant set the component sizes. A value you pass is used as
given.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 24 76

    * - Argument
      - Default
    * - ``N_1``, ``N_2``, ``H_b``
      - Boreholes of 200 m on a near-square grid, as many as keep the rated source heat
        (``0.75 × hp_capacity``) at 50 W per metre or less: one borehole up to 13.3 kW, 2 at 14 kW,
        2 × 2 at 30 kW, 3 × 3 at 100 kW.
    * - ``ground_flow_ref_lpm``
      - The flow that the rated source heat cools by 3 K: 3.84 L/min per kW with the default 25 % ethylene
        glycol (30.8 L/min at 8 kW), 3.58 with water. The boreholes share it evenly.
    * - ``E_pmp``
      - The upper bound of ASHRAE ground-loop pumping grade B, 21.3 W per kW (171 W at 8 kW). It counts in
        full in ``cop_sys [-]`` and warms the liquid on its way to the evaporator. ``hydraulic_pump``
        replaces it with a pump model.
    * - ``LMTD_ground_rated``
      - 6.5 K, the rating-point LMTD of the evaporator at the rated loop flow
        (:doc:`/validation/defaults`, *Heat-exchanger conductance*). Its conductance is
        ``UA_ground = hp_capacity / LMTD_ground_rated``, 1,231 W/K at 8 kW.
    * - ``m_dot_w_rated``
      - The water flow through the plate condenser that the nameplate heat warms by 5 K
        (``dT_w_rated``). ``0`` selects a coil without circulating water; give its
        ``LMTD_tank_hx_rated``.
    * - ``LMTD_tank_hx_rated``
      - 4.0 K, the rating-point LMTD of the plate condenser at that water flow. Its conductance is
        ``UA_tank_hx = hp_capacity / LMTD_tank_hx_rated``, 2,000 W/K at 8 kW.
    * - ``rps_rated``
      - The compressor speed that delivers the nameplate at :doc:`B0/W55 </concepts/shared/compressor>`,
        with water at 50 °C entering the condenser and at 55 °C leaving it.

At B0/W35, with 30 and 35 °C at the condenser, the default machine has a cycle COP of 4.04: the
condensing temperature is 2.0 K above the water outlet and the evaporating temperature is −6.7 °C.

The default refrigerant is R290, because the machine then charges its tank to the default upper set
point of 65 °C at full capacity. It ends that charge condensing at 72.0 °C, 3.0 K inside the 75 °C
limit of R290. A refrigerant with a lower :ref:`condensing limit <condensing-limit>` stops earlier, and
the constructor lowers the set points to that temperature and warns.

.. dropdown:: Reading the sizes of a machine

   The model carries what the constructor chose:

   .. code-block:: python

      from tmhp import GroundSourceHeatPumpBoiler

      gshpb = GroundSourceHeatPumpBoiler(hp_capacity=12_000)
      print(gshpb.N_1, gshpb.N_2, gshpb.H_b)       # 1 1 200.0
      print(round(gshpb.ground_flow_ref_lpm, 1))   # 46.1 L/min
      print(round(gshpb.E_pmp))                    # 256 W

.. dropdown:: The hottest tank with other refrigerants

   The cycle condenses at the tank temperature plus the approach of the tank heat exchanger,
   ``hp_capacity / K_tank_hx`` (7.0 K for the default machine), where ``K_tank_hx`` is the heat the
   exchanger carries per kelvin between the tank water and the condensing refrigerant. The hottest tank
   the nameplate duty can heat, the *cut-out*, is therefore ``T_cond_max`` less this approach: 57.9 °C
   for R410A, 58.0 °C for R32 and 54.2 °C for R407C.

   With the lumped tank a dynamic run charges on past the cut-out at the duty the limit leaves, as an
   inverter unit does (:ref:`Charging at the condensing limit <reduced-duty-charging>`). The constructor
   lowers an upper set point above the end of that charge to it, with an ``OperatingLimitWarning``: the
   default machine is capped at 62.8 °C for R410A, 62.7 °C for R32 and 58.8 °C for R407C, and the lower
   set point stays at 55 °C. With ``ref="R410A"`` give ``T_tank_w_upper_bound=62`` or lower.
   ``T_tank_w_setpoints_requested`` keeps the values you asked for.

   The cap is evaluated with the fluid from the ground at ``Ts``. Where another limit withholds the
   reduced duty with that fluid, it is the cut-out. Each step applies the end of the charge that the
   ground, as the step finds it, gives.

   ``condensing_limit_control="stop"`` models a fixed-speed unit: the charge ends at the cut-out, and the
   set points are capped there. For R407C the lower one then moves from 55 to 44.2 °C to stay 10 K below
   the upper one. The multi-node tanks always stop. Their coil has its own cut-out
   (:doc:`/concepts/shared/tank`), and the constructor refuses ``"reduce_duty"`` with them.

.. dropdown:: When the constructor warns

   The constructor raises a ``UserWarning`` when

   - a field you describe carries more than 80 W/m at the rated point;
   - the default flow is laminar in the U-tubes (``Re < 2300``), as with many boreholes on a small
     machine or with a viscous mixture (:doc:`/concepts/shared/loop-liquid`);
   - ``T_tank_w_upper_bound`` lies above the end of the charge, or so high that the refrigerant has no
     cycle there: at or above its critical temperature less the approach of the tank heat exchanger.

   Older names of some arguments are listed under :ref:`Deprecated arguments
   <api-gshpb-deprecated-arguments>`.

.. _boiler-steady-min-capacity:
.. _steady-state-a-request-without-an-operating-point:

Where the machine runs
======================

The :ref:`operating map <gshpb-operating-map>` shows the smallest and the largest duty of the default
machine over the temperature of the entering liquid. A request above the largest duty runs at it or just
below it, with ``capacity_clamped == "max"`` and the limit in ``capacity_binding``
(:ref:`capacity-binding`). One several times larger can leave the machine off, with
``failure_reason == "cycle_invalid"`` (:doc:`/results/failure-reasons`).

A request below the smallest is not run. The compressor delivers more than it even at its lowest speed,
and ``analyze_steady`` reports no part-time average: the row is off, with no heat, no power and a NaN COP.
It has ``failure_reason == "compressor_min_speed"`` and ``capacity_clamped == "min"``, and
``Q_min [W]`` says how much the machine would have delivered. With liquid at 0 °C and a 35 °C tank the
default machine delivers 1.90 kW at its lowest speed, so a request of 1 kW is not run.

A dynamic run does not meet this case: the thermostat asks for ``hp_capacity`` whenever it calls, and the
machine then runs for part of the step.

Cycle closures
==============

Two rules hold in every running row.

- **Superheat.** The gas leaves the evaporator ``dT_superheat`` above the evaporating temperature, so the
  refrigerant evaporates at least ``dT_superheat + dT_hx_min`` (5.5 K) below the entering liquid
  (:ref:`fixed-superheat`). With ``x_suction_min`` below 1 the discharge limit can lower the superheat
  (:ref:`suction-cooling-option`).
- **Tank heat exchanger.** The condensing temperature follows from the heat that is delivered, not from
  the request: ``Q_ref_tank = K_tank_hx × dT_ref_tank``. ``dT_ref_tank [K]``, the condensing refrigerant
  less the tank water, is the difference the cycle ran at. This matters where the compressor is at its
  lowest or highest speed.

.. dropdown:: How the approaches are found

   The evaporator approach, which is the entering liquid less the evaporating refrigerant, is found between
   the smallest value the superheat admits, 5.5 K by default, and 20 K. Where the heat exchanger could
   carry more than the duty at the smallest one, because a compressor at low speed meets an evaporator
   sized for the full capacity, the cycle runs there, with area to spare.

   ``tank_hx_residual [W]`` is the imbalance that remains at the tank heat exchanger. It is zero unless
   the closure could not be bracketed, as at the lowest pressure ratio.

Dynamic operation
=================

``analyze_dynamic`` follows the thermostat inside each step. The compressor starts when the tank falls
to ``T_tank_w_lower_bound`` (55 °C) and stops at ``T_tank_w_upper_bound`` (65 °C), possibly several
times in a long step (:ref:`time-step-and-thermostat`). Heat and power in a row are averages over the
whole step. The temperatures of the loop liquid come twice:

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 40 60

    * - Result key
      - What it holds
    * - ``runtime_fraction [-]``, ``hp_starts [-]``
      - The share of the step the compressor ran, and how often it started
    * - ``T_bhe [°C]``
      - The wall of the borehole, as the mean over the step
    * - ``T_bhe_f_in [°C]``, ``T_bhe_f_out [°C]``
      - The liquid entering and leaving the borehole, as the mean over the step, running or not
    * - ``T_bhe_f_in_running [°C]``, ``T_bhe_f_out_running [°C]``
      - The liquid while the compressor runs, which is what the evaporator sees. NaN on a step without a
        run

``min_on_time_s`` and ``min_off_time_s`` (default 0) hold the compressor to a minimum run and rest time.
No standby power is added to the off time.

Give the simulation step to ``analyze_dynamic``; the constructor's ``dt_s`` does not change a result.
Steps of one hour keep the tank within its bounds but average the hot-water draws. Use 10 to 15 minutes
or less where the draw profile matters.

.. dropdown:: How the ground and the cycle are closed inside a step

   The cycle of a step is solved against the liquid of the same step. The response of the borehole to
   the step's own load, the borehole resistance and the loop temperature difference are closed together
   with the cycle, to 10\ :sup:`-4` K. In every running row the refrigerant therefore evaporates below
   the liquid it cools: ``T_ref_evap_sat < T_bhe_f_out_running``.

   On a step with a part-time run, each load acts for its own time. The compressor extracts heat only
   while it runs, and a collector that charges the ground injects for the whole step. The ground history
   and the borehole wall take the mean net load. With the dynamic borehole, the ``_running`` temperatures
   are the mean over the run itself, so they do not jump when the thermostat switches inside a step.

   A ground coupler of your own without ``preview_wall_temperature_rise`` cannot evaluate a load before
   it is committed. The cycle then reads the outlet of the previous step.

   ``dt_s`` leaves the results alone because the g-function is tabulated from a lag time of one hour
   whatever ``dt_s`` is, with a straight line from zero for shorter lags.

Source-side mechanics
=====================

The ground enters the model as a wall temperature that follows the load history, and as a resistance
between this wall and the liquid in the pipes.

- **Field.** The wall temperature comes from the g-function of the ``N_1 × N_2`` field: the drop for
  each W/m of steady extraction [m·K/W], over the time since it started. It is computed once, so a step
  costs the same for one borehole and for a hundred. After about a month,
  boreholes side by side begin to cool each other (:ref:`the g-function of six fields
  <ground-fields-chart>`).
- **Borehole.** Liquid, pipes and grout hold heat, and the liquid needs minutes to pass. This dynamic
  borehole is on by default (``borehole_dynamics``). Without it, the source temperature would move by
  3 to 5 K at every start and stop (:doc:`/concepts/shared/ground-response`).
- **Liquid.** The loop carries 25 % ethylene glycol by default and may cool down to −8 °C. Near this
  limit the machine delivers less heat, and then stops (:doc:`/concepts/shared/loop-liquid`).
- **Long runs.** The g-function is computed for ``1.5 × t_max_s`` (``t_max_s`` is one year by default)
  and again for a longer run, so a run of several years gives the same ground temperatures for every
  ``t_max_s``.
- **Other fields.** Other layouts, unequal depths and other pipes are set up with :mod:`tmhp.borefield`
  (:doc:`/concepts/shared/bore-fields`).

Sink-side mechanics
===================

The tank is the hot-water tank of all three boilers: :doc:`/concepts/shared/tank` describes its balance,
the hot water a run reports and a tank whose level varies. Only the base GSHPB can also resolve layers of
hot and cold water (``tank_model``, :ref:`gshpb-tank-backends`).

Composed variants
=================

Five subclasses add a collector, or solar power with a battery, to the base boiler.
:doc:`/models/solar-and-battery` shows them all and runs a day through one of them. The collector, its
controller and the battery are those of the ASHPB variants (:doc:`/concepts/shared/subsystems`). The
base boiler and ``GSHPB_PV_ESS`` accept a UV lamp; the STC variants do not simulate a ``uv=`` lamp and
refuse one.

Two variants exist only here, because they put solar heat into the borehole field.

.. _stc-to-ground-loop:

Solar heat to the ground loop
-----------------------------

:class:`~tmhp.GSHPB_STC_ground` warms the borehole field for later. The tank is heated by the heat pump
alone. The collector loop runs between ``preheat_start_hour`` and ``preheat_end_hour``, while the
collector is warmer than the borehole wall and its heat exceeds the electricity of its pump. In every
step ``Q_sol_stc = Q_solar_ground + Q_l_stc``: what the collector absorbs goes to the ground or is lost
to the air.

.. dropdown:: When the collector loop starts and stops

   - A stopped loop starts when the idle collector is at least ``dT_stc_on`` (6 K) above the borehole wall
     and the water it would return at least ``dT_stc_off`` (2 K) above it.
   - A running loop goes on while its outlet stays ``dT_stc_off`` above the wall.
   - The loop does not run while the idle collector is below ``T_stc_freeze`` or the borehole wall below
     0 °C (``stc_freeze_protected [-]``). ``T_stc_freeze=None`` is for a loop filled with antifreeze.
   - A collector that idled above ``T_stc_lockout`` while the loop was held off is not started until it
     has cooled (``stc_stagnation_lockout [-]``).

   The controller and its protections are those of every collector
   (:doc:`/concepts/shared/subsystems`), with the borehole wall in place of the tank.

.. _stc-routed-between-tank-and-ground:

Solar heat routed between tank and ground
-----------------------------------------

:class:`~tmhp.GSHPB_STC_routed` decides in each step where the solar heat goes, to one place at a time.
By default a tank below its lower set point comes first, and the ground takes the rest. A function
passed as ``solar_router`` can decide otherwise.

- The heat goes to one side only: ``Q_stc_w_out − Q_stc_w_in = Q_solar_tank + Q_solar_ground``, with one
  of the two at zero. ``solar_route [-]`` names the side.
- On the way to the tank, the row gives the collector at the tank temperature the step ends with, and the
  charge stops at ``T_stc_tank_max`` within the step.
- A router that returns ``"off"`` in strong sun leaves the collector to heat up. At ``T_stc_lockout`` the
  loop is locked, and neither side is served until the collector has cooled.
