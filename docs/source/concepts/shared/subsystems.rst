.. rst-class:: model-theory

===============================
Solar collector, PV and battery
===============================

A solar thermal collector adds heat to the tank or to the ground, an array with a
battery supplies part of the electricity, and a UV lamp adds a small load. Each
follows a rule of its own, apart from the thermostat of the boiler. The lamp is an
option of the base boilers (``uv=``). The others make variants of the
:doc:`ASHPB </concepts/models/ashpb>` and the :doc:`GSHPB </concepts/models/gshpb>`.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 24 38 38

    * - Device
      - What it adds to the boiler
      - When it runs
    * - Collector in a pumped loop
      - Heat to the tank or the ground loop, ``Q_solar_tank [W]`` and
        ``Q_solar_ground [W]``; the pump, ``E_stc_pump [W]``
      - While the `controller <When the collector loop runs_>`_ finds a gain
    * - Collector in the mains line
      - Warmer make-up water, ``T_tank_w_in [°C]``
      - During draws in its daily window
    * - UV lamp
      - ``E_uv [W]``, and most of it as heat to the tank
      - By its own schedule
    * - Array and battery
      - Supply for all of ``E_tot [W]``; what is missing comes from the grid,
        ``E_grid_import [W]``
      - At every step: the array first, then the battery, then the grid

.. _ashpb-solar-inputs:

Solar inputs and the collector model
------------------------------------

The sun enters a run as two series of step averages in W/m²: ``I_DN_schedule``, the
**direct-normal** irradiance (the beam on a surface that faces the sun), and
``I_dH_schedule``, the **diffuse-horizontal** irradiance. Collector and array turn them
to their own plane, so they are not to be added up beforehand. Measured
global-horizontal data are split first with :func:`tmhp.weather.decompose_ghi_to_poa`,
whose ``dni`` and ``dhi`` columns are these two series. It reads times without a time
zone as local time in its ``tz``, and takes the sun at the index times. Averages over an
interval therefore go in with the index at the middle of the interval; for hourly
averages stamped at the start of the hour (``"-30min"`` when stamped at its end):

.. code-block:: python

   import pandas as pd
   from tmhp.weather import decompose_ghi_to_poa

   hours = pd.date_range("2026-03-20 09:00", periods=4, freq="h")  # local time, Seoul
   ghi = pd.Series([520.0, 670.0, 750.0, 760.0], index=hours)      # hourly averages [W/m²]
   poa = decompose_ghi_to_poa(ghi.shift(freq="30min"), 37.57, 126.98, tilt=35.0, azimuth=180.0)

Set ``start_time`` to the beginning of the first interval of the weather data, at local
midnight, and ``latitude``, ``longitude`` and ``utc_offset_h`` to the site: the position
of the sun follows from them. The default is Seoul at 00:00 on 20 March.

.. dropdown:: The collector equation, its default coefficients, and the clock

    **Equation.** The heat a collector of area :math:`A` collects falls with the mean
    temperature of its fluid above the outdoor air, :math:`\Delta T_m` (ISO 9806 /
    EN 12975, quasi-steady):

    .. math::

        \begin{aligned}
        Q_u &= A\,\bigl[\eta_0\,(K_b G_b + K_d G_d) \\
            &\qquad - a_1\,\Delta T_m - a_2\,\Delta T_m^2\bigr] \\
        K_b &= 1 - b_0\,(1/\cos\theta - 1)
        \end{aligned}

    :math:`G_b` and :math:`G_d` are beam and diffuse irradiance on the plane, and
    :math:`\theta` is the angle of incidence.

    **Coefficients.** The defaults are those of a representative single-glazed flat
    plate: ``eta0_stc`` 0.78, ``a1_stc`` 3.6 W/(m²·K), ``a2_stc`` 0.015 W/(m²·K²) and
    ``b0_stc`` 0.10. It stagnates at about 170 °C at 1000 W/m². Take the values of a
    given product from its datasheet, with ``A_stc`` the area they refer to.

    **Flow.** The pumped loops circulate the flow of the ISO test, 0.02 kg/(s·m²) of
    collector, unless ``dV_stc_w`` is set.

    **Sky.** Diffuse sky radiation follows Perez (``sky_model``), and the ground
    reflects 0.2 of the global irradiance (``albedo``).

    **Clock.** ``start_time`` is the local standard time of second 0, and the daily
    schedules of the boiler count from it. The default site is 37.57 °N, 126.98 °E with
    ``utc_offset_h`` 9. A beam given while the sun is below the horizon for a whole step
    is dropped with a warning: site or clock do not match the data.

.. _collector-controller:

When the collector loop runs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The *sink* is the tank or the ground loop, whichever the variant heats.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 12 38 24 26

    * - Rule
      - What it does
      - Argument, default
      - Result key
    * - Start
      - The pump starts when the idle collector is this much warmer than the sink, if
        the run would not stop at once
      - ``dT_stc_on``, 6 K
      - ``stc_active [-]``
    * - Stop
      - The pump stops when its outlet is less than this above the sink, or when it
        would collect less heat than the pump draws
      - ``dT_stc_off``, 2 K
      - ``stc_active [-]``
    * - Storage limit
      - Charging stops when the tank gets there, and starts again 2 K below
      - ``T_stc_tank_max``, 85 °C
      - ``stc_runtime_fraction [-]``
    * - Boiling
      - The loop stops when its outlet gets there
      - ``T_stc_boil``, 100 °C
      - ``stc_runtime_fraction [-]``
    * - Freezing
      - The loop is drained while the idle collector is colder than this
      - ``T_stc_freeze``, 4 °C
      - ``stc_freeze_protected [-]``
    * - Lock-out
      - A loop that is held off with its collector this hot waits until the collector has
        cooled 10 K below
      - ``T_stc_lockout``, 130 °C
      - ``stc_stagnation_lockout [-]``
    * - Daily window
      - The variants that can heat the ground loop also rest outside these hours
      - ``preheat_start_hour``, ``preheat_end_hour``, 6 to 18 h
      - ``stc_active [-]``

A limit can end a run within a step. ``stc_runtime_fraction [-]`` is the share of the
step the loop ran, and flow, pump power and delivered heat are averages of the step.

**A tank that is full before noon ends the collection for hours.** On a clear
day the idle collector is then above the lock-out temperature, and it stays there until
the sun weakens.

.. dropdown:: A full tank, a loop on the ground, freezing, and the state between steps

    **Full tank.** When the tank is at its limit a loop charging the tank stops and the
    collector idles at its stagnation temperature (``T_stc_stag [°C]``, 130–160 °C on a
    clear day). Water pumped into an absorber that hot would turn to steam, so the
    lock-out holds even if a draw cools the tank. On a clear day that fills the tank
    before noon a tank loop therefore collects nothing more until the sun has weakened
    enough for the idle collector to cool 10 K below the lock-out temperature;
    ``T_stc_lockout=None`` switches the lock-out off.

    **Ground.** After the tank has reached its limit a loop charging the tank starts
    again only once the tank is 2 K below it. A loop charging the ground loop of a GSHPB
    (the ground variant, and the routed variant on a step it sends to the ground) has no
    storage limit: it runs while the tank is held at its limit, and the tank stays held
    until it is 2 K below the limit.

    **Freezing.** A tank or preheat collector carries water (tank water
    or mains water), so the system is a drain-back one: while the idle collector is
    below ``T_stc_freeze`` (4 °C) the loop does not run and the collector is
    drained. A GSHPB collector on the ground loop circulates the loop liquid and
    follows the same rule; its flow is computed with the density and the heat capacity
    of water, whatever ``source_fluid`` is. ``T_stc_freeze=None`` declares a loop filled
    with antifreeze. A separate antifreeze loop with a heat exchanger is not modelled.

    **Thresholds.** With the default flow the outlet of a running collector is only a
    few kelvin above the inlet, so the 2 K of the stop rule decide in both directions.
    The start threshold matters for loops of low flow (``dV_stc_w``).

    **Idle collector.** The collector has no heat capacity in the model. Its idle
    temperature is the equilibrium one of the step.

    **State.** The pump latch, the hold at the limit and the lock-out are state of the
    run, and a run starts with all of them cleared. An ASHPB variant carries them in
    ``DynamicState.subsystem_state`` between ``step()`` calls; a GSHPB variant has
    no ``step()`` (its borehole response reads the whole load history) and keeps
    them within one ``analyze_dynamic()`` run.

Every step closes the heat balance of the collector::

   Q_sol_stc = (Q_stc_w_out − Q_stc_w_in) + Q_l_stc
   Q_stc_w_out − Q_stc_w_in = Q_solar_tank + Q_solar_ground

A sink that a variant does not report counts as 0. The routed variant delivers to the one
sink it chooses at the step.

.. _ashpb-stc-preheat:

.. _stc-preheat:

The solar preheat circuit
-------------------------

The collector sits in the mains line that feeds the tank. The mixing valve takes its
cold water from the mains directly, so only the water that enters the tank passes the
collector. The mains pressure drives the flow, and there is no pump power.

The collector is bypassed without a draw, outside the window from
``preheat_start_hour`` to ``preheat_end_hour`` (6 to 18 h), when it would cool the feed, and when it
is colder than ``T_stc_freeze``. When its outlet reaches ``T_stc_tank_max`` it is
bypassed for the rest of the step. There is no pump to hold off, and so no lock-out.

Between draws no water flows, and on a clear day the collector idles **far above
100 °C**. The next draw passes through it. Check ``T_stc_stag [°C]`` before you rely on
this circuit where draws are rare. :doc:`/tutorials/solar-preheat` runs the variant
through a clear day and compares its compressor electricity with the base boiler's.

.. _stc-tank-loop:

The solar tank loop
-------------------

A pump circulates tank water through the collector, under the rules of
`When the collector loop runs`_ alone: the daily window does not apply
(:class:`~tmhp.ASHPB_STC_tank`, :class:`~tmhp.GSHPB_STC_tank`).

UV lamp
-------

A :class:`~tmhp.subsystems.UVLamp` switches on ``num_switching`` times per
``period_sec``, for ``exposure_sec`` each. Pass it as ``uv=`` to a base boiler or to a
PV and battery variant; the STC variants do not simulate a lamp and refuse ``uv=``.

``E_uv [W]`` is the average over the step: an exposure of 12 s is 12 s of lamp energy
at any ``dt_s``. ``E_tot [W]`` includes it, and the COP does not. The tank receives
``Q_uv_tank = heat_to_water_fraction · E_uv``. The default fraction of 0.9 stands for a
lamp in a quartz sleeve inside the tank with its ballast (about 90 % efficient)
outside; with both inside it is 1.0.

.. _pv-ess:

Solar power and a battery
-------------------------

.. chart:: run-chart
   :data: pv-battery-day
   :name: ashpb-pv-ess-balance
   :alt: A clear day of an ASHPB with a 10 m² array, for a battery of 8 kWh and one of 1 kWh. The array delivers 8.9 kWh, nearly all of it while the boiler is off. The large battery stores 8.2 kWh and serves most of the evening run. The small one is full before 10:00, and 6.8 kWh are discarded.

   A clear day of an ASHPB with a 10 m² array and two draws, at 7:00 and 20:00. The
   array is far weaker than the running boiler and works while the boiler
   rests, so the battery decides how much of its power is used. The 1 kWh battery is the
   default.

The array serves the boiler first: the running heat pump for the part of the step it runs,
and a UV lamp for the whole step. What it has left charges the battery, and
what the battery cannot take is discarded (``E_dump [W]``): **nothing is sold to the
grid**. When the array is short, the battery discharges, and the grid supplies the
rest. Every loss is a result, so each step closes, in W:

.. code-block:: text

   E_pv_out  = Q_l_ctrl + E_pv_to_inv + E_ess_chg + E_dump
   E_tot     = E_inv_out + E_grid_import
   E_inv_out = eta_inv * (E_pv_to_inv + E_ess_dis)
   Q_l_inv   = (1 - eta_inv) * (E_pv_to_inv + E_ess_dis)
   E_ess_chg - E_ess_dis = C_ess_max * dSOC_ess/dt + Q_l_ess

**The battery starts empty, below its own floor.** ``SOC_init`` is 0, and a battery does
not discharge below ``SOC_min``, 0.10. The first tenth of its capacity is therefore
charged once and stays in the battery: it costs 0.11 kWh of array power for each kWh of
capacity. Give ``SOC_init=0.10`` for a battery that has been in use. Every
``analyze_dynamic`` starts from ``SOC_init`` again.

.. dropdown:: Sizes, efficiencies and the totals

    **Sizes.** The array of the chart with its larger battery (the capacity is in
    joules), here for a battery that has been in use:

    .. code-block:: python

        from tmhp import ASHPB_PV_ESS
        from tmhp.subsystems import EnergyStorageSystem
        from tmhp.subsystems import PhotovoltaicSystem

        model = ASHPB_PV_ESS(
            pv=PhotovoltaicSystem(A_pv=10),
            ess=EnergyStorageSystem(
                C_ess_max=8 * 3.6e6, SOC_init=0.10
            ),
        )

    ``analyze_dynamic`` takes ``I_DN_schedule`` and ``I_dH_schedule`` as for the
    collector variants. The GSHPB variant is :class:`~tmhp.GSHPB_PV_ESS`.

    **Efficiencies.**

    .. list-table::
        :class: stack-narrow stack-term
        :header-rows: 1
        :widths: 34 20 46

        * - Efficiency
          - Default
          - Where it acts
        * - ``eta_ctrl``, charge controller
          - 0.95
          - On all of the array output
        * - ``eta_ess_chg``, ``eta_ess_dis``
          - 0.90 each
          - Inside the battery
        * - ``eta_inv``, inverter
          - 0.95
          - On the DC power that goes to the boiler

    **Totals.** ``E_tot`` is the whole electric draw of the system: compressor, the outdoor
    fan ``E_ou_fan`` (ASHPB) or the source-loop pump ``E_pmp`` (GSHPB), and the UV
    lamp ``E_uv`` when one is attached. ``cop_grid [-]`` is
    ``Q_tank_w_out / E_grid_import``, and NaN at a step that takes nothing from the grid.

    **Exergy.** The electricity bought, ``X_grid_fuel [W]``, is ``E_grid_import``. The light
    the array absorbs, ``X_sol [W]``, is part of ``X_natural_in [W]``, and ``Xst_ess [W]`` is
    ``C_ess_max * dSOC_ess/dt``. The power of a UV lamp is in ``E_tot``, which the array, the
    battery and the grid supply together. See :ref:`exergy-of-a-period`.
