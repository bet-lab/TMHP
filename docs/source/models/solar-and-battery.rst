==========================
Solar and battery variants
==========================

Add a solar thermal collector, or a photovoltaic (PV) array with a
battery, to an ASHPB (air-to-water) or a GSHPB. Each variant is a
subclass of its base boiler: it takes the base boiler's arguments and a
component object, and its dynamic results carry the component's keys.

.. container:: model-navigation

   `Variants`_
   `Build a variant`_
   `ASHPB with PV and a battery`_
   `GSHPB with a routed collector`_
   `Read the results`_
   `Theory and API`_

Variants
========

Each variant needs a component object and, for a dynamic run, the
irradiance schedules ``I_DN_schedule`` and ``I_dH_schedule``.

.. list-table::
   :class: stack-narrow stack-term
   :header-rows: 1
   :widths: 23 7 28 20 22

   * - Variant
     - Base
     - What it adds
     - Extra inputs
     - Result keys it adds
   * - :class:`~tmhp.ASHPB_STC_preheat`
     - ASHPB
     - A collector in the mains line heats the make-up water before it
       enters the tank. The mains pressure drives the flow, so there is no
       pump.
     - ``stc=``; irradiance
     - ``Q_solar_tank [W]``, `collector keys`_
   * - :class:`~tmhp.ASHPB_STC_tank`
     - ASHPB
     - A pumped collector loop draws tank water, heats it and returns it to
       the tank.
     - ``stc=``; irradiance
     - ``Q_solar_tank [W]``, `collector keys`_
   * - :class:`~tmhp.ASHPB_PV_ESS`
     - ASHPB
     - A PV array and a battery supply the boiler's electricity, and the
       grid supplies the rest.
     - ``pv=``, ``ess=`` (optional); irradiance
     - `PV and battery keys`_
   * - :class:`~tmhp.GSHPB_STC_preheat`
     - GSHPB
     - A collector in the mains line heats the make-up water before it
       enters the tank. The mains pressure drives the flow, so there is no
       pump.
     - ``stc=``; irradiance
     - ``Q_solar_tank [W]``, `collector keys`_
   * - :class:`~tmhp.GSHPB_STC_tank`
     - GSHPB
     - A pumped collector loop draws tank water, heats it and returns it to
       the tank.
     - ``stc=``; irradiance
     - ``Q_solar_tank [W]``, `collector keys`_
   * - :class:`~tmhp.GSHPB_STC_ground`
     - GSHPB
     - A pumped collector loop puts the collected heat into the borehole
       field. No solar heat enters the tank.
     - ``stc=``; irradiance
     - ``Q_solar_ground [W]``, `collector keys`_
   * - :class:`~tmhp.GSHPB_STC_routed`
     - GSHPB
     - Each step, a router sends the collected heat to the tank or to the
       borehole field, never to both.
     - ``stc=``, ``solar_router=`` (optional); irradiance
     - ``solar_route [-]``, ``Q_solar_tank [W]``, ``Q_solar_ground [W]``,
       `collector keys`_
   * - :class:`~tmhp.GSHPB_PV_ESS`
     - GSHPB
     - A PV array and a battery supply the boiler's electricity, and the
       grid supplies the rest.
     - ``pv=``, ``ess=`` (optional); irradiance
     - `PV and battery keys`_

Build a variant
===============

1. Make the component. :class:`~tmhp.subsystems.SolarThermalCollector`
   is a 2 m² flat-plate collector and
   :class:`~tmhp.subsystems.PhotovoltaicSystem` a 5 m² array, both tilted
   35° and facing south. :class:`~tmhp.subsystems.EnergyStorageSystem`
   is a 1 kWh battery that starts empty.
2. Set the site and the clock on the collector or the array. Without
   ``latitude``, ``longitude`` and ``utc_offset_h`` the sun is placed for
   Seoul. ``start_time`` is the local time of simulation second 0: set it
   to the beginning of the first interval of your weather data, at local
   midnight. The clock window of the preheat, ground and routed collectors
   (``preheat_start_hour`` to ``preheat_end_hour``) counts hours from
   second 0, not from ``start_time``.
3. Pass the component and any argument of the base boiler as keywords,
   for example ``ASHPB_PV_ESS(pv=pv, hp_capacity=12_000)``. The GSHPB
   variants keep the single mixed tank: they refuse
   ``tank_model="stratified"`` and the other multi-node tanks
   (``NotImplementedError``). The ASHPB has only the mixed tank.
4. Run ``analyze_dynamic`` with ``I_DN_schedule`` and ``I_dH_schedule``,
   the direct-normal and diffuse-horizontal irradiance in W/m² for each
   step. Without them the irradiance is zero. The other arguments are
   those of the base boiler.

``analyze_steady`` takes no irradiance and returns the base boiler's
point, so use a dynamic run to see what a component adds.

A UV lamp has no variant class: pass a :class:`~tmhp.subsystems.UVLamp`
as ``uv=`` to the base boiler or to a PV and battery variant (see the UV
lamp section of :doc:`/concepts/shared/subsystems`). The collector variants do
not take ``uv``.

Both examples below run one clear March day in Seoul in 5-minute steps,
with outdoor air at 5 °C and a tank that starts at 50 °C. At noon and at
19:00 the tank supplies 120 L of mixed water at 40 °C.

.. code-block:: python

   import numpy as np
   import pandas as pd
   import pvlib

   dt_s = 300
   n_steps = 24 * 3600 // dt_s

   # Clear-sky DNI and DHI for Seoul on the start day (step midpoints).
   site  = pvlib.location.Location(37.57, 126.98, "Asia/Seoul")
   times = pd.date_range("2026-03-20", periods=n_steps, freq=f"{dt_s}s", tz="Asia/Seoul")
   sky   = site.get_clearsky(times + pd.Timedelta(seconds=dt_s / 2))

   dhw = np.zeros(n_steps)
   for hour in (12, 19):
       dhw[(times.hour == hour) & (times.minute < 20)] = 6e-3 / 60  # 6 L/min [m³/s]

   day = dict(
       simulation_period_sec = n_steps * dt_s,
       dt_s                  = dt_s,
       T_tank_w_init_C       = 50.0,
       dhw_usage_schedule    = dhw,
       T0_schedule           = np.full(n_steps, 5.0),
       I_DN_schedule         = sky["dni"].to_numpy(),
       I_dH_schedule         = sky["dhi"].to_numpy(),
   )

   def kwh(df, key):
       return df[key].sum() * dt_s / 3.6e6

ASHPB with PV and a battery
===========================

Run the day through an ASHPB with the default array and battery.

.. code-block:: python

   from tmhp import ASHPB_PV_ESS
   from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem

   pv = PhotovoltaicSystem(start_time="2026-03-20")
   model = ASHPB_PV_ESS(pv=pv, ess=EnergyStorageSystem())
   df = model.analyze_dynamic(**day)

   keys = ("E_tot [W]", "E_pv_out [W]", "E_pv_to_inv [W]",
           "E_grid_import [W]", "E_dump [W]")
   for key in keys:
       print(f"{key:<18} {kwh(df, key):.2f} kWh")

The boiler uses 5.23 kWh (``E_tot [W]``). The array produces 5.59 kWh
(``E_pv_out [W]``), mostly while the heat pump is off: the heat pump runs
at midnight to charge the cold tank, and during and just after the draws
at noon and at 19:00. Only 0.20 kWh of the array output goes
straight to the inverter (``E_pv_to_inv [W]``). The battery is full
before noon and charges again in the afternoon; it covers the start of
each draw and is empty before the draw ends. At noon it then gives the
heat pump the little that the array charges between two runs. The grid
supplies the remaining 3.44 kWh (``E_grid_import [W]``). There is no grid
export, so 2.92 kWh of array output is discarded (``E_dump [W]``).

A step the heat pump runs part of is split at the run. The array and the
battery serve the running load for the time it runs, taken as the middle of
the step; for the rest of the step the array charges the battery. The row
holds the averages, so one step can both charge and discharge the battery.
In hourly steps, with the inputs averaged over each hour, the same day sends
0.18 kWh straight to the inverter and takes 3.38 kWh from the grid. Two things
still differ. The draw spread over an hour changes when the heat pump runs and
for how long, and the battery then follows the sun and the load of an hour
instead of five minutes.

GSHPB with a routed collector
=============================

Run the same day through a GSHPB with the default collector.

.. code-block:: python

   from tmhp import GSHPB_STC_routed
   from tmhp.subsystems import SolarThermalCollector

   stc = SolarThermalCollector(start_time="2026-03-20")
   model = GSHPB_STC_routed(stc=stc)
   df = model.analyze_dynamic(**day)

   steps = df["solar_route [-]"].value_counts()
   print(f"Tank steps {steps.get('tank', 0)}, ground steps {steps.get('ground', 0)}")
   for key in ("Q_solar_tank [W]", "Q_solar_ground [W]", "E_stc_pump [W]"):
       print(f"{key:<18} {kwh(df, key):.2f} kWh")

While there is sun on the collector within its clock window
(``preheat_start_hour`` to ``preheat_end_hour``), the router picks where
the heat goes. The default, :func:`~tmhp.default_solar_router`, picks the
tank while it is below its lower set point (``T_tank_w_lower_bound``,
55 °C by default) and the borehole field otherwise. The collector
loop then runs if its controller allows it at that destination.

On this day the collector runs for 108 steps. For 4 of them, during and
just after the noon draw, the tank is below 55 °C and receives
0.39 kWh (``Q_solar_tank [W]``). The other 104 put 9.41 kWh into the
ground (``Q_solar_ground [W]``). The collector pump draws 0.45 kWh, which
``E_tot [W]`` includes.

To choose the destination yourself, pass ``solar_router``: a function
that receives ``hour_of_day``, ``T_tank_w``, ``T_tank_lower``, ``T_bhe``
and ``T0`` (temperatures in °C) as keywords and returns ``"tank"``,
``"ground"`` or ``"off"``.

.. _variant-result-keys:

Read the results
================

These are the main keys the variants add to the rows of
``analyze_dynamic``. For the keys of the base boilers, see
:doc:`/results/result-keys`.

Collector keys
--------------

.. list-table::
   :class: key-index
   :header-rows: 1
   :widths: 36 64

   * - Key
     - Meaning
   * - ``Q_solar_tank [W]``
     - Solar heat the tank receives from the preheated make-up water or
       from the collector loop. The heat of the loop's pump, which also
       reaches the tank, is not included.
   * - ``Q_solar_ground [W]``
     - Solar heat the collector loop puts into the borehole field.
   * - ``solar_route [-]``
     - Destination of the step: ``"tank"``, ``"ground"`` or ``"off"``.
   * - ``E_stc_pump [W]``
     - Collector-loop pump power, averaged over the step and included in
       ``E_tot [W]``. Zero for the preheat variants.
   * - ``stc_active [-]``
     - Whether the collector ran in the step.
   * - ``stc_runtime_fraction [-]``
     - Share of the step the collector ran.
   * - ``stc_freeze_protected [-]``
     - Whether the freeze protection kept the collector from running.
   * - ``stc_stagnation_lockout [-]``
     - Whether the stagnation lock-out kept the collector from running.
   * - ``Q_sol_stc [W]``
     - Solar heat the collector absorbs.
   * - ``Q_l_stc [W]``
     - Heat the collector loses to the outdoor air. An idle collector loses
       all it absorbs.
   * - ``eta_stc [-]``
     - Collector efficiency: heat the water gains over the irradiance on the
       collector.
   * - ``X_sol_stc [W]``
     - Exergy of the light the collector absorbs, part of
       ``X_natural_in [W]``. NaN on a step it does not run in.
   * - ``T_stc_w_in [°C]``
     - Water entering the collector.
   * - ``T_stc_w_out [°C]``
     - Water leaving the collector.
   * - ``T_stc_stag [°C]``
     - Temperature of the idle collector.

PV and battery keys
-------------------

.. list-table::
   :class: key-index
   :header-rows: 1
   :widths: 36 64

   * - Key
     - Meaning
   * - ``E_pv_out [W]``
     - Output of the array.
   * - ``E_ctrl_out [W]``
     - Output of the array after the charge controller.
   * - ``E_pv_to_inv [W]``
     - Array power sent straight to the inverter.
   * - ``E_ess_chg [W]``
     - Power that charges the battery.
   * - ``E_ess_dis [W]``
     - Power the battery gives back.
   * - ``SOC_ess [-]``
     - State of charge of the battery at the end of the step.
   * - ``E_inv_out [W]``
     - Inverter output. With ``E_grid_import [W]`` it makes ``E_tot [W]``.
   * - ``E_grid_import [W]``
     - Power the grid supplies.
   * - ``E_dump [W]``
     - Array power that neither the boiler nor the battery can take. It is
       discarded: there is no grid export.
   * - ``Q_l_ctrl [W]``
     - Loss of the charge controller.
   * - ``Q_l_inv [W]``
     - Loss of the inverter.
   * - ``Q_l_ess [W]``
     - Loss of the battery.
   * - ``cop_grid [-]``
     - ``Q_tank_w_out [W]`` over ``E_grid_import [W]``. NaN on a step
       without grid import.
   * - ``X_sol [W]``
     - Exergy of the light the array absorbs, part of ``X_natural_in [W]``.
   * - ``Xst_ess [W]``
     - Change of the energy in the battery, which is all exergy. Negative on
       a step that ends with less in the battery than it began with.
   * - ``X_tot_sys [W]``
     - Exergy the system takes in: ``X_grid_fuel [W]``, which is the grid
       import, and ``X_natural_in [W]``.
   * - ``Xc_sys_tot [W]``
     - Exergy destroyed in the system: the boiler's ``Xc_…`` columns and
       ``X_c_pv [W]``, ``X_c_ctrl [W]``, ``X_c_ess [W]`` and ``X_c_inv [W]``.

Theory and API
==============

The collector model, the loop controller and its protections, and the PV
and battery balances are in :doc:`/concepts/shared/subsystems`; the variants
of each family are in the Composed variants sections of
:doc:`ASHPB theory </concepts/models/ashpb>` and
:doc:`GSHPB theory </concepts/models/gshpb>`. For a collector in the mains
line over a day, compared with the base boiler, see
:ref:`Preheat mains water with a solar collector <solar-preheat-example>`.

For constructor parameters and defaults, see the variant classes in
:doc:`/api/models/ashpb` and :doc:`/api/models/gshpb`, and the components
in :doc:`/api/support/subsystems`.
