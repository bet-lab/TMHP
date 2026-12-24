=========
Run a day
=========

For the ASHPB (air-to-water), ``analyze_dynamic`` solves the same refrigerant cycle as
``analyze_steady`` at every time step, coupled to a tank-energy balance
and any active subsystems. This page walks through the simplest possible
call — 24 hours of operation against a constant outdoor temperature and
zero DHW draw — so you can see the shape of the per-step result before
adding realistic schedules in the
:doc:`How-to guides <../tutorials/index>`.

Minimum viable example
======================

As in :doc:`quickstart`, this first dynamic example uses the ASHPB.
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

Adding two hot-water draws
==========================

The guide :doc:`Simulate a day of hot water use <../tutorials/realistic-dynamic-simulation>`
starts the tank at 55 °C, varies the outdoor temperature from −3 to
13 °C and requests 100 L of hot water. Follow the compressor starts in
the plot. In the cold morning the discharge temperature limit of R32 breaks
the heating into short pieces. From 09:00 the compressor charges at the
reduced duty its condensing temperature limit leaves.

.. figure:: ../_static/dynamic_24h_timeseries.svg
    :alt: The draw peaks at 07:00 and 19:00. The tank cools from 62 °C to
        57 °C in the early morning, broken runs hold it at 58 °C, and
        reduced-duty charging lifts it to 63 °C and holds it there from
        18:00 to 22:00. Cumulative system COP ends at 2.18.
    :align: center
    :width: 100%

    The R32 boiler uses the default controls, including frost and defrost.
    The R32 condensing temperature limit caps the default 60–65 °C
    thermostat band at 60–63 °C, shown by the dashed lines. Cumulative
    COP divides heat to the tank by total electricity since midnight.

What the result contains
========================

``analyze_dynamic`` returns a ``pandas.DataFrame`` with one row per
time step. The available columns depend on the model and its options.
Some quantities appear in both methods. Others are specific to a run,
such as the step time and compressor runtime. See the
:doc:`result key tables </results/result-keys>` for availability.

- **Cycle state points** — ``P_ref_*`` pressures, ``T_ref_*``, ``h_ref_*``,
  ``s_ref_*`` at compressor / expander / evaporator / condenser nodes,
  compressor speed and efficiencies: values **while the compressor runs**.
- **Energy flows** — ``Q_ref_tank [W]``, ``Q_ref_ou [W]``,
  ``E_cmp [W]``, fan / pump auxiliary power, ``E_tot [W]``. These are
  **averages over the step**: the running cycle's rate times the fraction
  of the step the compressor ran, so ``df["E_cmp [W]"].sum() * dt_s`` is
  the energy used. Power of subsystems that do not follow the compressor
  (collector pump, UV lamp) is their own step average.
- **Flows** — refrigerant ``m_dot_ref [kg/s]`` and outdoor air
  ``dV_ou_a [m3/s]``: step averages. The ground / source loop flow
  ``dV_bhe_f [m3/s]``: the loop's flow while it circulates. Tank and
  draw-off flows ``dV_tank_w_*``, ``dV_mix_*``: at the end-of-step tank
  temperature, as the tank balance uses them.
- **Temperatures** — ``T_tank_w [°C]`` at the end of the step; outdoor-air
  and refrigerant temperatures while the compressor runs; ground / source
  loop fluid ``T_bhe_f*`` averaged over the step (they follow the loop's
  load, which flows only part of the step), with
  ``T_bhe_f*_running [°C]`` the fluid while the compressor runs (NaN on a
  step it did not run).
- **Operation** — ``hp_is_on`` (the compressor ran at some point in the
  step), ``runtime_fraction [-]`` (the fraction it ran, 0-1),
  ``hp_starts [-]`` (compressor starts in the step) and
  ``failure_reason``.
- **Tank state** — Read ``T_tank_w [°C]`` at the end of the step. The
  default ASHPB tank stays full and omits ``tank_level [-]`` in dynamic
  runs. Set ``tank_always_full=False`` or ``prevent_simultaneous_flow=True``
  to track the fill fraction and ``dV_mix_w_out_unmet [m3/s]``, the flow
  the tank could not supply. ``dV_mix_w_out [m3/s]`` measures delivery.

- **Hot-water service** — ``Q_dhw_request [W]``, the heat the draw
  schedule asks for (the scheduled flow at the service set point
  ``T_mix_w_out``, counted from the mains temperature), and
  ``Q_dhw_unmet [W]``, the part of it that was not delivered: the water
  left the mixing valve below the set point because the tank was colder
  than it, or a level-varying tank could not supply the flow. Both are 0
  on a step without a draw. See :ref:`hot-water-service`.
- **Figures of merit** — ``cop_ref [-]``, ``cop_sys [-]`` of the running
  cycle (``NaN`` on steps it did not run); equal to the step-average heat
  over the step-average compressor (and fan / source pump) power.
- **Exergy** (``X_* [W]`` flows, ``Xc_* [W]`` destruction) — averages over
  the step, so they add up like the energy flows and each component's
  balance closes on a partially run step. Source-side flows are evaluated
  at the running fluid state and multiplied by the run fraction (exergy is
  not linear in temperature). ``X_eff_* [-]`` are ratios of step averages.

You can pull any of these out by name once the run finishes:

.. code-block:: python

   # Daily system COP, skipping the first hour of warm-up: heat over
   # electricity. A plain mean of cop_sys would weight a step the
   # compressor ran for 10 s like one it ran throughout.
   df_steady = df.iloc[60:]
   cop_day = df_steady["Q_ref_tank [W]"].sum() / df_steady["E_tot [W]"].sum()
   print(f"Daily COP_sys: {cop_day:.2f}")

For the full column list, run a short simulation and read
``df.columns.tolist()``.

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
the thermostat band lets the tank fall too far before the compressor starts
— it is a result about the system, not a solver failure.

Did the heat pump run when it was called?
-----------------------------------------

Outside its operating range the compressor does not run however long the
thermostat calls -- a hot tank in very cold air, for one, can put the
discharge temperature above the compressor's limit. Such a step is an off row
with a ``failure_reason``; nearer the limit the unit runs at a reduced duty
(``capacity_clamped == "max"``). Nothing is printed per step.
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

- Pass real weather to ``T0_schedule`` (hourly data resampled to ``dt_s``)
  and a realistic DHW profile to ``dhw_usage_schedule``.
- Save the run to disk by passing
  ``result_save_csv_path="run.csv"``.
- For solar-coupled or PV/ESS variants, instantiate the corresponding
  subclass (``ASHPB_STC_preheat``, ``ASHPB_STC_tank``, ``ASHPB_PV_ESS``,
  or the GSHPB counterparts) and pass the additional schedules
  (``I_DN_schedule`` direct-normal and ``I_dH_schedule`` diffuse-horizontal
  irradiance, ``T_sup_w_schedule``) as
  documented under :doc:`/api/models/ashpb` and
  :doc:`/api/models/gshpb`.

.. _time-step-and-thermostat:

Time step and the thermostat
============================

The ASHPB requests 60 and 65 °C as its lower and upper bounds.
For the R32 boiler here, the condensing limit lowers the upper bound
to about 63 °C. Read ``ashpb.T_tank_w_lower_bound`` and
``ashpb.T_tank_w_upper_bound`` for the effective values. A 15 kW machine on the
default 151 L tank fills a 5 K band in
about 3.5 minutes, so with any step longer than that the tank reaches a
bound part-way through a step. ``analyze_dynamic`` and ``step()``
follow the thermostat inside each step:

- The tank heat balance over the step is linearised in the tank
  temperature (draw-off, envelope loss and subsystem heat), and the
  switching events are found on its exact solution: the compressor
  stops when the tank reaches the upper bound and starts when it falls to
  the lower bound, possibly several times in one long step.
- The cycle is quasi-steady: it is solved once per step at the mean tank
  temperature of the compressor's run in that step, and the step reports
  the run-time fraction with the averaged heat and power.
- The tank update itself stays the implicit balance over the step, fed
  with that average heat, so the first-law balance closes for every
  ``dt_s``.

Results therefore converge as ``dt_s`` shrinks instead of drifting with
it. For the default ASHPB, a 24 h run with hot-water draws gives the same
daily heat input and electricity within about 2 % from 60 s to 900 s
steps, and never exceeds the upper bound. What a
long step still loses is the resolution of its inputs: a 30-minute draw
averaged over an hourly step is a gentler draw, so the tank dips less
and hourly results differ from minute results by the inputs, not by the
controller. A 1-minute step resolves typical hot-water draws; 10–15 min
steps (common co-simulation exchange intervals) are fine for daily or
annual energy.

The constructors refuse set points outside 0–100 °C, and the heat pump
never heats the tank past 100 °C even when a minimum run time (below)
holds it past the upper bound; the solar collector loops stop at their own
storage limit (``T_stc_tank_max``, 85 °C). If heat from another source takes
the tank above 100 °C anyway, a ``RuntimeWarning`` says so: the lumped
tank has no boiling or relief valve.

By default the compressor can start and stop at any moment. Real
compressors are held to a minimum run and rest time (typically 3–5
minutes); set ``min_on_time_s`` / ``min_off_time_s`` on the boiler to
apply them. A minimum run holds the compressor past the upper bound, so
the tank overshoots it by up to ``hp_capacity * min_on_time_s / C_tank``.

The three boilers also have an *envelope stop*: the tank temperature at which
the nameplate duty would condense above ``T_cond_max``, that is the saturation
temperature at the condensing-limit pressure (the bubble point for a blend)
less the tank heat-exchanger approach ``hp_capacity / K_tank_hx``. The approach
is 7.01 K, so the stop is 67.99 °C for the default R290 boilers (``T_cond_max``
75 °C) and 57.99 °C for an R32 ASHPB (65 °C).

An inverter unit does not stop there: it slows its compressor and keeps
charging at the duty the limit leaves. That is the default,
``condensing_limit_control="reduce_duty"``. The run goes on past the envelope
stop, the tank approaching the limit as a first-order lag that is solved inside
the step, and ends where the limit leaves less than the smallest duty the
compressor runs at (or at 100 °C, ``hp_stop_reason == "boiling_limit"``, if
that comes first). This applies in the source states in which the condensing
limit governs that whole stretch. In the others (a cold source that brings in
the pressure-ratio ceiling, the freezing limit, a discharge-temperature limit
or a low speed ceiling) the charge ends at the envelope stop, and
``reduced_duty_withheld`` says why. Its value is ``"cycle"`` where a cycle did
not run as required and gave no name;
:doc:`/concepts/shared/condensing-limit-charging` lists what that can be. One of
those causes is a limit that the check of the source state did not see, and with
such a limit the charge depends on the step size. See
:ref:`ashpb-reduced-duty-charging` and
:ref:`Charging at the condensing limit <reduced-duty-charging>`.

With ``condensing_limit_control="stop"`` (a fixed-speed unit) the charge ends at
the envelope stop. So it does in the ``"stratified"`` and ``"hybrid"`` tanks of
the GSHPB. An upper set point above the end of the charge is capped there (see
:ref:`GSHPB default sizing <gshpb-defaults>`); the default 65 °C of the R290
GSHPB and WSHPB lies below it with either option.

The end of the charge matters when a minimum run time would carry the run past
it: this protection stop outranks the minimum run time. With
``min_on_time_s=1800``, a 2 h run from 50 °C with no draw (7 °C outdoor air for
the ASHPB, ground and source water at the default 16 °C) stops the compressor
once, in a ``condensing_limit`` stop and not in a ``condensing_temp_above_max``
step, with 60, 300 and 600 s steps alike: the default R290 GSHPB and WSHPB
within 0.1 K of 73.0 °C, an R32 ASHPB within 0.1 K of 63.2 °C. With ``"stop"``
they stop at 67.99 °C and 57.99 °C, the tank peaking within 0.03 K below the
stop. Without a stop, a minimum run would carry the tank past it by an amount
that depends on the step.

The envelope stop also acts in a ``"stratified"`` or ``"hybrid"`` tank whose coil
water is hotter than the tank mean the thermostat reads (a coil in the top
node): there the stop is the run time at the nameplate duty after which the
water around the coil gets to the envelope stop, found on trial steps of the
node model. While the thermostat still calls at the stop, the compressor holds
the water at it (it runs the share of the step that delivers the heat the water
loses, one start), instead of failing step after step; a lumped tank called at
the end of its charge is held there against its losses the same way. Such a
step is a normal stop: ``failure_reason`` stays ``"none"`` and
``hp_stop_reason`` is ``"condensing_limit"``.

``hp_on_schedule`` limits when the heat pump may run, as windows
``[(start_h, end_h), ...]`` of the hour of day (``start_h <= hour <
end_h``). ``None`` (the default) is always; an empty list has no window,
so the heat pump never runs, as ``[(0, 0)]``.
