=========
Run a day
=========

``analyze_steady`` answers for one moment. ``analyze_dynamic`` follows
the same machine through a schedule: at every time step it solves the
refrigerant cycle, then updates the tank the cycle heats. This page runs
the simplest day there is, 24 hours at 5 °C outdoors with nobody using
hot water, and reads the result.

Minimum viable example
======================

As in :doc:`quickstart`, this first dynamic example uses the ASHPB (air-to-water).
For a ground or water source, or for heating and cooling a room,
:doc:`choose a model </models/index>`.

.. code-block:: python

   import numpy as np

   from tmhp import AirSourceHeatPumpBoiler

   ashpb = AirSourceHeatPumpBoiler(ref="R32")

   simulation_period_sec = 24 * 3600       # 24 hours
   dt_s                  = 60              # 1-minute time step
   n_steps               = simulation_period_sec // dt_s

   dhw_usage_schedule = np.zeros(n_steps)  # m³/s per step (no draw)
   T0_schedule        = np.full(n_steps, 5.0)  # outdoor 5 °C, flat

   df = ashpb.analyze_dynamic(
       simulation_period_sec = simulation_period_sec,
       dt_s                  = dt_s,
       T_tank_w_init_C       = 50.0,
       dhw_usage_schedule    = dhw_usage_schedule,
       T0_schedule           = T0_schedule,
   )

.. chart:: run-chart
   :data: first-day
   :name: first-day-run
   :alt: Three short runs of the compressor in 24 hours. The first lifts the tank from 50 to 63 °C at once, the others start at 11:59 and 23:50 when the tank has cooled to 60 °C. The heat to the tank falls as the tank warms, in the second and third run from their start.

   The run of the code above. The R32 condensing temperature limit caps the default
   60–65 °C thermostat band at 60–63 °C, shown by the dashed lines.

The tank starts below the lower line, so the compressor starts at once
and stops 14.0 minutes later at 63 °C. Above about 56 °C the condensing limit
leaves less than the full 15 kW, and the compressor lowers its duty as the
tank warms (:doc:`/concepts/shared/condensing-limit-charging`). Nobody draws
water, and the tank loses only about 50 W through its wall. It takes until
11:59 to cool to 60 °C, where the second run of the day begins. The third
and last starts at 23:50.

What the result contains
========================

``analyze_dynamic`` returns a ``pandas.DataFrame`` with one row per
time step. These columns describe the run above:

.. list-table::
    :header-rows: 1
    :widths: 32 68
    :class: stack-narrow stack-term

    * - Column
      - What it holds
    * - ``T_tank_w [°C]``
      - Tank temperature at the end of the step
    * - ``runtime_fraction [-]``
      - Share of the step the compressor ran, from 0 to 1
    * - ``Q_ref_tank [W]``
      - Heat to the tank, averaged over the step
    * - ``E_tot [W]``
      - All electricity the machine used, averaged over the step
    * - ``cop_sys [-]``
      - COP of the running machine; ``NaN`` in a step it did not run
    * - ``capacity_binding``
      - The limit that held the heat below what was asked, if one did.
        Here it is ``condensing_temperature`` while the compressor heats
        the tank above 56 °C

Energy flows are averages over the step, so sums are energy:
``df["E_tot [W]"].sum() * dt_s`` is the electricity of the day in joules.
States of the cycle belong to the running compressor and are ``NaN`` while
it is off. The daily COP is therefore a ratio of sums:

.. code-block:: python

   # Daily system COP, skipping the first hour of warm-up: heat over
   # electricity. A plain mean of cop_sys would weight a step the
   # compressor ran for 10 s like one it ran throughout.
   df_steady = df.iloc[60:]
   cop_day = df_steady["Q_ref_tank [W]"].sum() / df_steady["E_tot [W]"].sum()
   print(f"Daily COP_sys: {cop_day:.2f}")

.. dropdown:: The other columns, by group

   The available columns depend on the model and its options. The
   :doc:`result key tables </results/result-keys>` list them all, and
   ``df.columns.tolist()`` lists those of a run.

   - **Cycle state points**: ``P_ref_*`` pressures, ``T_ref_*``, ``h_ref_*``,
     ``s_ref_*`` at compressor / expander / evaporator / condenser nodes,
     compressor speed and efficiencies: values **while the compressor runs**.
   - **Energy flows**: ``Q_ref_ou [W]``, ``E_cmp [W]``, fan and pump power.
     **Averages over the step**: the running cycle's rate times the fraction
     of the step the compressor ran. Power of subsystems that do not follow the
     compressor (collector pump, UV lamp) is their own step average.
   - **Flows**: refrigerant ``m_dot_ref [kg/s]`` and outdoor air
     ``dV_ou_a [m3/s]``: step averages. The ground / source loop flow
     ``dV_bhe_f [m3/s]``: the loop's flow while it circulates. Tank and
     draw-off flows ``dV_tank_w_*``, ``dV_mix_*``: at the end-of-step tank
     temperature, as the tank balance uses them.
   - **Temperatures**: outdoor-air and refrigerant temperatures while the
     compressor runs; ground / source loop fluid ``T_bhe_f*`` averaged over the
     step (they follow the loop's load, which flows only part of the step), with
     ``T_bhe_f*_running [°C]`` the fluid while the compressor runs (NaN on a
     step it did not run).
   - **Operation**: ``hp_is_on`` (the compressor ran at some point in the
     step), ``hp_starts [-]`` (compressor starts in the step) and
     ``failure_reason``.
   - **Tank state**: the default ASHPB tank stays full and omits
     ``tank_level [-]``. Set ``tank_always_full=False`` or
     ``prevent_simultaneous_flow=True`` to track the fill fraction and
     ``dV_mix_w_out_unmet [m3/s]``, the flow the tank could not supply.
     ``dV_mix_w_out [m3/s]`` measures delivery.
   - **Hot-water service**: ``Q_dhw_request [W]``, the heat the draw
     schedule asks for (the scheduled flow at the service set point
     ``T_mix_w_out``, counted from the mains temperature), and
     ``Q_dhw_unmet [W]``, the part of it that was not delivered: the water
     left the mixing valve below the set point because the tank was colder
     than it, or a level-varying tank could not supply the flow. Both are 0
     on a step without a draw.
   - **Figures of merit**: ``cop_ref [-]``, ``cop_sys [-]`` of the running
     cycle; equal to the step-average heat over the step-average compressor
     (and fan / source pump) power.
   - **Exergy** (``X_* [W]`` flows, ``Xc_* [W]`` destruction): averages over
     the step, so they add up like the energy flows and each component's
     balance closes on a partially run step. Source-side flows are evaluated
     at the running fluid state and multiplied by the run fraction (exergy is
     not linear in temperature). ``X_eff_* [-]`` are ratios of step averages.

.. _hot-water-service:

Was the hot water delivered?
----------------------------

A draw schedule is a request, not a guarantee. The mixing valve blends tank
water with mains water to the service set point (``T_mix_w_out``, 40 °C);
once the tank is colder than the set point the valve passes tank water
unmixed and the water arrives cold. Every boiler model and combination
reports this per step (``Q_dhw_request [W]``, ``Q_dhw_unmet [W]``), and
``analyze_dynamic`` ends with one ``tmhp.dhw.DHWUnmetWarning`` when a run
left demand unmet. The totals of a run:

.. code-block:: python

   from tmhp.dhw import summarize_dhw_service

   service = summarize_dhw_service(df, dt_s)
   print(f"unmet: {service['Q_dhw_unmet [kWh]']:.2f} kWh "
         f"of {service['Q_dhw_request [kWh]']:.2f} kWh "
         f"on {service['dhw_unmet_steps [-]']} steps")

``summarize_dhw_service`` returns the requested, delivered and unmet heat
[kWh], the unmet fraction, the number of draw steps and of steps left
short, and the coldest delivery;
``tmhp.simulation_summary.print_dhw_service_summary(df, dt_s)`` prints
them. A shortfall within 0.01 K of the set point counts as met. Unmet hot
water means the machine or the tank is too small for the draw profile, or
the thermostat band lets the tank fall too far before the compressor starts.
It is a result about the system, not a solver failure.

Did the heat pump run when it was called?
-----------------------------------------

Outside its operating range the compressor does not run however long the
thermostat calls. A hot tank in very cold air, for one, can put the
discharge temperature above the compressor's limit. Such a step is an off row
with a ``failure_reason``; nearer the limit the unit runs at a reduced duty
(``capacity_clamped == "max"``). A charge that reaches the limit stops there
and is held while the call lasts, with the limit in ``hp_stop_reason``. Nothing
is printed per step.
``analyze_dynamic`` ends with one ``tmhp.OperatingLimitWarning`` when it
happened, and the totals are attached to the result:

.. code-block:: python

   limits = df.attrs["operating_limits"]      # or tmhp.summarize_operating_limits(df, dt_s)
   print(f"called but off: {limits['off_steps [-]']} steps {limits['off_reasons']}")
   print(f"reduced duty:   {limits['limited_steps [-]']} steps {limits['limited_bindings']}")
   print(f"tank minimum:   {limits['T_tank_w_min [°C]']:.1f} °C")

The warning names each limit and what removes it
(:ref:`operating-limit-warning`). To stop a batch at such a run, turn the
warning into an exception with ``warnings.simplefilter("error",
tmhp.OperatingLimitWarning)``.

Common next moves
=================

- Add hot-water draws and a changing outdoor temperature:
  :doc:`Simulate a day of hot water use </tutorials/realistic-dynamic-simulation>`.
- Pass real weather to ``T0_schedule`` (hourly data resampled to ``dt_s``)
  and a realistic DHW profile to ``dhw_usage_schedule``.
- Choose the time step, and set minimum run and rest times for the
  compressor: :doc:`/concepts/shared/thermostat`.
- Save the run to disk by passing
  ``result_save_csv_path="run.csv"``.
- Attach a solar collector, PV or a battery:
  :doc:`/models/solar-and-battery`.
