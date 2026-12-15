============================
``failure_reason`` semantics
============================

Every ``analyze_steady`` result carries a ``failure_reason`` key. It
is a diagnostic *report* — independent of whether the result dict
contains usable cycle numbers — that lets callers branch on *why* a
step looks the way it does without having to inspect the cycle
internals. This page is the reference for what each value means and
when to branch on it.

Invalid input versus an unsolvable point
========================================

The two are kept apart. An input outside its physical range — NaN or infinity,
a negative capacity, UA, flow or load, an efficiency outside (0, 1], a
temperature that cannot be °C (a kelvin value such as ``Ts=300``), a lower tank
set point above the upper one, a schedule whose length is not the step count, or
a ``simulation_period_sec`` that ``dt_s`` does not divide — raises
``ValueError`` before anything is computed, with the message
``"<name> must be …, got <value>"``. Valid inputs for which no cycle closes are
not errors: they return a result whose ``failure_reason`` says why. A zero boiler
load (``Q_ref_tank = 0``) is valid and returns the off result with
``failure_reason == "none"``; a negative or NaN one is invalid.

The values
==========

``analyze_steady`` can return the values in the tables below. The first seven
are common to every released family (ASHPB, GSHPB, WSHPB, ASHP, GSHP); the
remaining ones are specific to one family or to the ground-coupled solve path.

Common to all families
----------------------

.. list-table::
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result dict carries cycle numbers?
    * - ``none``
      - Cycle closed and the SciPy optimiser converged.
      - Yes — trust ``E_cmp``, ``Q_ref_*``, ``cop_*``.
    * - ``hx_not_converged``
      - HX residual exceeded tolerance, but the cycle itself
        produced a state.
      - Depends on the family. ASHPB, GSHPB, WSHPB, ASHP and every
        ``analyze_dynamic`` row: no — off-mode (``hp_is_on = False``,
        ``E_cmp = 0``, ``Q_ref_tank = 0``, NaN COP). GSHP
        ``analyze_steady``: yes — the unconverged cycle state, to be
        treated as approximate. ``converged == False`` throughout. On the
        boilers this reason is reported only when no smaller duty runs
        either (see *A request above a limit* below).
    * - ``optimizer_failed``
      - SciPy couldn't satisfy its own success criteria, even
        though the cycle returned a state.
      - Depends on the family. ASHPB, GSHPB, WSHPB, ASHP and every
        ``analyze_dynamic`` row: no — off-mode. GSHP
        ``analyze_steady``: yes — numbers exist, but the
        evaporating-temperature choice is not provably optimal.
    * - ``cycle_invalid``
      - The cycle itself was infeasible at the requested
        operating point, or the solved cycle is not an operating
        point (``failure_detail`` says which check rejected it). The
        model falls back to off-mode (``E_cmp = 0``,
        ``Q_ref_tank = 0``).
      - No — only off-mode placeholders.
    * - ``pr_above_max``
      - The compressor pressure ratio exceeded ``PR_cycle_max``
        (default 11 for every family, the single-stage scroll limit). The
        single-stage envelope is rejected rather than clamped, so no cycle
        state is produced. Reported instead of ``cycle_invalid`` when the
        last pressure-ratio check was a ceiling violation. A boiler
        request above the ceiling that a smaller duty meets is not a
        failure (see *A request above a limit* below).
      - No — only off-mode placeholders (``E_cmp = 0``,
        ``Q_ref_tank = 0``).
    * - ``discharge_temp_above_max``
      - The compressor discharge temperature exceeds ``T_dis_max``
        (default 150 °C for R32, 135 °C for every other refrigerant;
        ``T_dis_max=None`` switches the check off) even under the
        discharge-temperature control (suction superheat down to 0 K, then
        wet suction down to ``x_suction_min``, by default 0.9 for every
        refrigerant for now), at every duty the
        model tried: the request, smaller duties down to the speed floor
        and, for ASHP and the boilers' ``analyze_steady``, larger ones. A
        request that a *smaller* duty meets is not a failure: it returns that
        duty with ``capacity_clamped == "max"`` and ``capacity_binding ==
        "discharge_temperature"``. A dynamic boiler step does the same: it
        runs at the reduced duty (its run time and step-average heat follow
        from it) and is an off step with this reason only when no duty fits.
        The other limits a smaller duty cures are answered the same way (see
        *A request above a limit* below). A request that is only too *small*
        (at a large lift the efficiency falls towards low speed and the
        discharge runs hotter there, while a larger duty runs) has no
        operating point either, and is reported with this reason: no larger
        duty is run in its place (:mod:`tmhp.min_capacity`).
      - No — only off-mode placeholders (``E_cmp = 0``,
        ``Q_ref_tank = 0``).
    * - ``condensing_temp_above_max``
      - The condensing pressure exceeds the dew pressure at ``T_cond_max``,
        the top of the compressor envelope (default by refrigerant: R410A,
        R32, R407C 65 °C; R290, R1234yf 75 °C; R134a 80 °C; R717 70 °C; never
        above 0.9 of the critical pressure; ``T_cond_max=None`` switches
        the check off), at every duty the model tried. The condensing
        temperature is the demand-side temperature plus the condenser
        approach, so a smaller duty lowers it: a boiler request that a
        *smaller* duty meets is not a failure, it returns the duty that
        condenses on the limit with ``capacity_clamped == "max"`` and
        ``capacity_binding == "condensing_temperature"`` (steady and
        dynamic). The reason is reported when no duty fits — the tank, room
        or ground is itself at the limit — and for a boiler request whose
        condensing temperature would be above the critical point (formerly
        ``cycle_invalid``) when a tenth of it is still above the limit.
      - No — only off-mode placeholders (``E_cmp = 0``,
        ``Q_ref_tank = 0``).

A request without an operating point at the speed floor (all families)
----------------------------------------------------------------------

.. list-table::
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result dict carries cycle numbers?
    * - ``compressor_min_speed``
      - No operating point delivers the request: at ``rps_min`` the
        compressor delivers more than the request at every operating point
        the search tried (:mod:`tmhp.min_capacity`; there is no minimum
        output set beforehand). The unit does not run: ``capacity_clamped ==
        "min"``, ``capacity_binding == "compressor"``, ``Q_min [W]`` the least
        of those deliveries (a diagnostic, not a threshold), and
        ``Q_unmet [W]`` (ASHP, GSHP) the whole request. This reason comes
        before the source-freezing limit, which is checked only on an
        operating point. It is the answer of every family's
        ``analyze_steady`` and of every space-conditioning dynamic step; a
        boiler's dynamic step runs the compressor while its tank thermostat
        calls (that control is unchanged).
      - No — off-mode placeholders (``hp_is_on = False``, no heat, no power,
        NaN COP), with ``Q_min [W]``.

Liquid-source families (GSHP, GSHPB, WSHPB)
-------------------------------------------

.. list-table::
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result dict carries cycle numbers?
    * - ``source_fluid_freezing``
      - The source-loop liquid would run below its
        operating limit -- its freezing point plus 3 K: -8.0 °C for the
        default 25 % ethylene glycol of GSHP and GSHPB, 3 °C for the default
        water of WSHPB -- at every duty the model tried: it already reaches
        the heat pump below the limit (``failure_detail ==
        "source_inlet_below_limit"``), or it leaves below it even at the
        compressor's lowest speed (``"source_outlet_below_limit"``). A request
        that a *smaller* duty keeps on the limit is not a failure: it returns
        that duty with ``capacity_clamped == "max"`` and ``capacity_binding ==
        "source_fluid_freezing"``, in ``analyze_steady`` and in every dynamic
        step. On the speed floor no smaller duty runs. Fill the loop with an
        antifreeze mixture, or a stronger one
        (``source_fluid="MEG-30%"``; see :ref:`source-fluid`).
      - No — only off-mode placeholders.

ASHPB only
----------

.. list-table::
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result dict carries cycle numbers?
    * - ``t_cond_below_t_in``
      - The condensing temperature was at or below the tank/loop inlet
        water temperature, so heat cannot flow to the water at that
        operating point. Takes precedence over ``pr_above_max`` and
        ``cycle_invalid`` when it is the reason the cycle returned no
        state.
      - No — only off-mode placeholders.

Ground-coupled solve path (GSHP and GSHPB with an active ground loop)
---------------------------------------------------------------------

When the ground loop is solved jointly with the cycle (the ground-flow and
approach solvers in ``ground_flow_control``), a point that cannot be met is
returned as a *failed requested point*: ``converged == False``,
``hp_is_on == False``, heat and power columns set to ``0.0`` and COP columns
``NaN``. The reason is one of the following (the common values above can
also appear).

.. list-table::
    :header-rows: 1
    :widths: 30 70

    * - Value
      - Means
    * - ``pressure_ratio_limit``
      - The cycle was invalid and the last pressure-ratio check hit
        ``PR_cycle_min`` or ``PR_cycle_max``. It replaces ``cycle_invalid``
        in this path. (An envelope rejection keeps its own reason:
        ``discharge_temp_above_max`` or ``condensing_temp_above_max``.)
    * - ``compressor_min_speed``
      - The requested duty is below what the compressor delivers at
        ``rps_min`` at every loop flow tried (``capacity_clamped == "min"``):
        the unit is off, as in every family (*Common to all families*), and
        ``Q_min [W]`` is the least floor delivery of those flows.
    * - ``compressor_max_speed``
      - The requested duty is above what the compressor delivers at
        ``rps_max`` (``capacity_clamped == "max"``).
    * - ``compressor_capacity_limit``
      - The delivered duty differs from the request for another reason
        than the min/max speed clamp.
    * - ``compressor_speed_limit``
      - The compressor-speed solve did not converge and the row carried no
        more specific reason.
    * - ``load_hx_capacity_insufficient``
      - The load-side heat exchanger (indoor coil or tank condenser) could
        not transfer the required duty.
    * - ``ground_hx_capacity_insufficient``
      - The ground heat exchanger could not supply the required evaporator
        duty at any approach temperature in the search band.

A request above a limit (boilers)
---------------------------------

An inverter unit asked for more than an
operating limit allows does not stop: its controller lowers the compressor
frequency until the limit holds. This applies to the boilers (asked for a
fixed duty) and to ``AirSourceHeatPump``, which reports the same
``capacity_binding`` names plus ``"cycle"`` for a coil at its largest airflow
and the widest approach the search admits. So when the requested duty has no operating
point for one of the reasons below and a smaller duty has one,
``analyze_steady`` and each dynamic step return the **largest duty that runs**
(found to 1 % of the request), not a failure:

.. list-table::
    :header-rows: 1
    :widths: 34 26 40

    * - The request fails with
      - ``capacity_binding``
      - Why a smaller duty helps
    * - ``condensing_temp_above_max``, or ``cycle_invalid`` without a
        ``failure_detail`` (no cycle: condensing at or above the critical
        point) when the duties that run end on the condensing limit
      - ``"condensing_temperature"``
      - A smaller condenser approach lowers the condensing pressure. The
        duty that condenses on the limit is found by a secant on the
        condensing temperature (three cycle solves), not by the ladder.
    * - ``discharge_temp_above_max``, or ``cycle_invalid`` with
        ``failure_detail == "discharge_state_undefined"``
      - ``"discharge_temperature"``
      - A smaller condenser approach lowers the condensing pressure and
        with it the discharge temperature.
    * - ``pr_above_max``
      - ``"pressure_ratio"``
      - The condenser and the source heat exchanger both need a smaller
        approach, so the pressure ratio falls.
    * - ``hx_not_converged``
      - ``"outdoor_coil"`` (ASHPB), ``"source_heat_exchanger"`` (GSHPB, WSHPB)
      - The source heat exchanger has less heat to absorb. Not tried when
        ``failure_detail == "outdoor_coil_excess_at_min_airflow"``: a
        smaller duty makes that worse.

The result is a running point with ``capacity_clamped == "max"``,
``Q_max [W]`` (the duty delivered) and ``Q_request [W]`` (the duty asked for);
``capacity_binding`` names the limit that is active *at the point returned* --
what bounds its delivered duty, not where the duty search stopped -- so every
request that lands on the same operating point reports the same limit. When
more than one is active, the first of these names it:

1. ``"pressure_ratio"`` -- the point sits on ``PR_cycle_max`` (the source heat
   exchanger then asks for a larger approach than the ceiling leaves it);
2. ``"compressor"`` -- the point's own solve already runs at the speed ceiling
   ``rps_max``. Every larger duty asked for delivers this same point, so a
   refusal further up the search belongs to the request, not to the point
   (an 8 kW R290 ASHPB at W55/A-12 delivers 8,998 W at ``rps_max`` for a
   request of 12, 20 or 40 kW alike, and reports ``"compressor"`` for all
   three, although the 40 kW search was refused by the outdoor coil above
   about 33 kW of gross duty);
3. the limit the next larger duty tried ran into -- the search closed on that
   limit's boundary.

``"compressor"`` is also the value for a request met at the speed ceiling
without any reduction. When no smaller duty runs, the result is the off state
with the request's own ``failure_reason``.

Not reduced: ``cycle_invalid`` for any other cause, ``t_cond_below_t_in`` and
``optimizer_failed``. A request with no cycle at all is, with the boilers, a
condensing temperature -- the tank temperature plus the condenser approach
the duty needs -- at or above the critical point. With the condensing limit
it is treated as beyond that limit: reduced onto it when a smaller duty runs
and the duties that run end on the limit, reported as
``condensing_temp_above_max`` when a tenth of the request is still above the
limit, and otherwise left as it is. With ``T_cond_max=None`` it stays a
failure: the largest smaller duty would sit on the critical point itself, a
state no machine runs at.

``failure_detail``
------------------

Two kinds of failure carry one more key, ``failure_detail``, that says which
check failed.

A boiler (ASHPB, GSHPB, WSHPB) ``analyze_steady`` result whose cycle the
solver accepted but which is not an operating point is reported as
``cycle_invalid``; ``failure_detail`` names the check
(``tmhp.dynamic_context.unphysical_cycle_detail``). An ASHPB
``analyze_steady`` result reported as ``hx_not_converged`` because no outdoor
approach lets the outdoor coil carry the evaporator duty within the fan's flow
limits names the limit it fails at (the off-mode row carries it; the request
is first retried at smaller duties as described above). The outdoor-approach search solves the band
of approaches the fan can serve from the coil's capacity margins at its largest
and smallest airflow; these values say why that band is empty.

.. list-table::
    :header-rows: 1
    :widths: 32 18 50

    * - ``failure_detail``
      - With ``failure_reason``
      - Means
    * - ``duty_or_power_undefined``
      - ``cycle_invalid``
      - Delivered heat or compressor power is non-finite or not positive.
    * - ``discharge_state_undefined``
      - ``cycle_invalid``
      - The compressor discharge temperature or enthalpy is non-finite —
        typically a low overall efficiency at a high pressure ratio,
        which puts the discharge enthalpy outside the refrigerant's
        equation-of-state range.
    * - ``min_speed_duty_above_capacity``
      - ``cycle_invalid``
      - The compressor sits on its speed floor (``capacity_clamped ==
        "min"``) yet delivers more than the nameplate ``hp_capacity``.
    * - ``outdoor_coil_short_at_max_airflow``
      - ``hx_not_converged`` (ASHPB)
      - At every outdoor approach the cycle reaches (up to the
        pressure-ratio ceiling or the 20 K search bound), the outdoor coil
        absorbs less than the evaporator duty even at the fan's largest
        flow. A larger ``UA_ou_rated`` or ``dV_fan_a_max``, or a smaller
        request, moves the point into range.
    * - ``outdoor_coil_excess_at_min_airflow``
      - ``hx_not_converged`` (ASHPB)
      - At every outdoor approach, down to 1 K, the outdoor coil absorbs more
        than the evaporator duty even at the fan's smallest flow: the fan
        cannot turn down far enough. A smaller ``dV_fan_a_min`` moves the
        point into range; a real unit would cycle its fan.
    * - ``outdoor_coil_no_band``
      - ``hx_not_converged`` (ASHPB)
      - The coil is short at the largest flow at some approaches and in
        excess at the smallest flow at others, with no approach in between
        at which the fan can carry the duty.

The key is present only on those results, and only on ``analyze_steady``
dicts; it is not a dynamic-frame column (an ``analyze_dynamic`` row that could
not be solved carries ``failure_reason`` alone).

``pr_below_min`` is *not* a ``failure_reason`` value. A pressure ratio
below ``PR_cycle_min`` is held on the floor and the cycle is still
solved: a control action of a running machine, not a limit, so nothing is
warned or printed. GSHP and ASHPB rows say so with ``pr_floor_active``; on
every family ``pr_cmp [-]`` then equals ``PR_cycle_min``.

How to branch on it
===================

The safest pattern depends on which question you're asking.

**"Is this step physically meaningful?"** Use the cycle output
directly. Off-mode rows have ``E_cmp [W] == 0``:

.. code-block:: python

   ok = df["E_cmp [W]"] > 0

This is robust across all ``failure_reason`` values and is
also the recommended check inside ``analyze_dynamic``, where
``failure_reason`` is per-step.

The ``analyze_dynamic`` frames of ASHPB, GSHPB and WSHPB carry a
``failure_reason`` column. A step on which the thermostat did not call
for heat, or on which the compressor ran, is ``none``. A step that was
called but whose cycle could not be solved carries the reason and is an
off-mode row: ``hp_is_on == False``, ``converged == False``, zero heat and
power, NaN COP, and no heat into the tank or out of the ground. The call
for heat persists, so the next step tries again.

**"Which steps were stopped, and why?"** Look at
``failure_reason`` directly (``df.attrs["operating_limits"]`` has the counts
of a dynamic run; :ref:`operating-limit-warning`):

.. code-block:: python

   from collections import Counter

   print(Counter(df["failure_reason"]))
   # e.g. Counter({'none': 1392, 'hx_not_converged': 47, 'cycle_invalid': 1})

**"Is this row trustworthy for a metric I care about?"** Combine
the converged flag with the failure reason:

.. code-block:: python

   trustworthy = (df["converged"]) & (df["failure_reason"] == "none")

.. _operating-limit-warning:

Being told: ``OperatingLimitWarning``
=====================================

A reason in a result key is easy to miss, so the models also say it. Every
notice that the machine did not do what it was asked is one warning category,
``tmhp.OperatingLimitWarning`` (a ``UserWarning``):

.. list-table::
    :header-rows: 1
    :widths: 24 76

    * - Where
      - What is reported
    * - ``analyze_steady``
      - One warning for the *final* result of a call whose compressor was
        asked to run and does not (``failure_reason`` other than ``"none"``)
        or delivers less than asked (``capacity_clamped == "max"``). It names
        the model and the call, the request and what is delivered, the limit
        in words with its value, and what removes it. The trial solves a call
        makes on the way (duty reduction, frost mean) never warn. A request
        without an operating point at the speed floor
        (``compressor_min_speed``) is the unit off and is reported like any
        other off point, with the least floor delivery found.
    * - ``analyze_dynamic``
      - Nothing per step. One warning at the end of a run in which a step was
        stopped or limited: the steps on which the compressor was called but
        did not run (by reason, with the first time), the steps on which it
        ran below the requested duty, and what that left unserved -- the
        lowest tank temperature, the time below the lower set point and the
        hot water not delivered for a boiler, the unmet load for ASHP and
        GSHP. The same totals are in ``df.attrs["operating_limits"]``.
    * - Construction
      - A boiler whose upper set point is above what its compressor envelope
        reaches says so once (the set points are capped; see
        ``condensing_temp_above_max`` below).
    * - Hot water
      - ``tmhp.dhw.DHWUnmetWarning`` (a subclass): a run delivered less hot
        water than its draw schedule asked for (:ref:`hot-water-service`).

.. code-block:: python

   import warnings
   import tmhp

   warnings.simplefilter("error", tmhp.OperatingLimitWarning)   # stop at the first
   warnings.simplefilter("always", tmhp.OperatingLimitWarning)  # report every point
   warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)  # none

Without a filter a steady warning is issued **once per model and limit**: the
first point a model is stopped by ``discharge_temp_above_max`` is reported in
full and says that later ones are not, so a sweep of thousands of points
prints a handful of lines. The rows are not affected -- every point carries
its ``failure_reason``, ``capacity_clamped`` and ``capacity_binding`` -- and
``"always"`` reports each one. ``tmhp.operating_limits.reset_notices(model)``
starts over for a model.

The totals of a dynamic result, also for rows collected from ``step()`` (which
does not warn):

.. code-block:: python

   limits = tmhp.summarize_operating_limits(df, dt_s)   # == df.attrs["operating_limits"]
   limits["off_steps [-]"], limits["off_reasons"]       # called but did not run
   limits["limited_steps [-]"], limits["limited_bindings"]

``tmhp.simulation_summary.print_operating_limit_summary(df, dt_s)`` prints
them, and ``tmhp.operating_limits.warn_if_operating_limited(df, dt_s, who,
model)`` gives a frame of ``step()`` rows the report ``analyze_dynamic`` gives.

Each limit in words, and what to do
-----------------------------------

The warnings take their wording from this table
(``tmhp.operating_limits.LIMITS``). A limit that stops a point is named by
``failure_reason``; the same limit on a point that runs at a reduced duty is
named by ``capacity_binding`` (the quoted values marked *binding*).

.. list-table::
    :header-rows: 1
    :widths: 26 34 40

    * - ``failure_reason`` / ``capacity_binding``
      - In words
      - What to do
    * - ``discharge_temp_above_max``, ``"discharge_temperature"`` (binding)
      - The compressor discharge temperature is above its protection limit
        T_dis_max, even with the suction superheat taken to 0 K and wet
        suction.
      - Reduce the temperature lift (a lower tank or supply temperature, or a
        warmer source), or use a refrigerant that discharges cooler (R290,
        R134a) or the efficiency map of the actual compressor. T_dis_max=<°C>
        sets the limit of another compressor.
    * - ``condensing_temp_above_max``, ``"condensing_temperature"`` (binding)
      - The condensing temperature is above T_cond_max, the top of the
        compressor envelope.
      - Lower the temperature the heat is delivered at (the tank set points of
        a boiler), or use a refrigerant with a higher limit (R290, R134a).
        T_cond_max=<°C> sets the limit of another compressor.
    * - ``pr_above_max``, ``"pressure_ratio"`` (binding)
      - The compressor pressure ratio is above PR_cycle_max, the single-stage
        limit.
      - Reduce the temperature lift (a lower tank or supply temperature, or a
        warmer source). PR_cycle_max=<ratio> sets the limit of another
        compressor.
    * - ``source_fluid_freezing``
      - The source-loop liquid would run below its operating limit, its
        freezing point plus 3 K.
      - Fill the loop with an antifreeze mixture, or a stronger one
        (source_fluid='MEG-30%'), or take less heat from the source.
    * - ``hx_not_converged``
      - A heat exchanger cannot carry the duty inside its flow range and the
        approach temperatures the search admits.
      - Reduce the request, or enlarge the heat exchanger that is short (its
        UA or its largest flow); failure_detail names the fan limit on the
        air-source boiler.
    * - ``"outdoor_coil"`` (binding)
      - The outdoor coil is short of the evaporator duty at the fan's largest
        airflow.
      - Reduce the request, or give the outdoor coil and fan of the actual
        unit (UA_ou_rated, dV_fan_a_max).
    * - ``"source_heat_exchanger"`` (binding)
      - The source heat exchanger cannot absorb the evaporator duty at the
        approach temperatures the search admits.
      - Reduce the request, raise the source temperature or flow, or enlarge
        the source heat exchanger.
    * - ``"cycle"`` (binding)
      - A coil is at its largest airflow and the widest approach temperature
        the search admits.
      - Reduce the request, or size the machine for it (hp_capacity scales the
        coils and the compressor).
    * - ``compressor_max_speed``, ``"compressor"`` (binding)
      - The compressor is at its maximum speed (rps_max).
      - Size the machine for the load (hp_capacity), or reduce the request.
    * - ``cycle_invalid``
      - No refrigerant cycle closes at this condition (for example a
        condensing temperature at or above the critical point), or the solved
        cycle is not an operating point.
      - Check the temperatures against the refrigerant's range and reduce the
        lift or the request; failure_detail names the check where there is
        one.
    * - ``t_cond_below_t_in``
      - The condensing temperature is at or below the water entering the
        condenser, so no heat can flow to the water.
      - Check the tank and water-loop temperatures given for this point.
    * - ``optimizer_failed``
      - The operating-point search did not settle: a numerical failure, not a
        limit of the machine.
      - Treat the point as unsolved (a neighbouring condition usually solves),
        and report a condition that fails repeatedly.
    * - ``pressure_ratio_limit``
      - The cycle is invalid and its pressure ratio is at PR_cycle_min or
        PR_cycle_max (ground-coupled solve).
      - Reduce the temperature lift (a lower tank or supply temperature, or a
        warmer source).
    * - ``compressor_min_speed``
      - No operating point delivers the request here: at its minimum speed
        rps_min the compressor delivers more at every operating point the
        search tried (the least of them is Q_min [W] of the row), and the unit
        does not run for the request.
      - A smaller unit, or storage that takes the surplus, or a lower rps_min
        if the compressor turns slower.
    * - ``compressor_capacity_limit``
      - The delivered duty differs from the request for another reason than
        the compressor's speed limits (ground-coupled solve).
      - Reduce the request, or check the compressor's speed range against it.
    * - ``compressor_speed_limit``
      - The compressor-speed solve did not converge (ground-coupled solve).
      - Treat the point as unsolved (a neighbouring condition usually solves),
        and report a condition that fails repeatedly.
    * - ``load_hx_capacity_insufficient``
      - The load-side heat exchanger (indoor coil or tank condenser) cannot
        transfer the duty.
      - Reduce the request, or enlarge the load-side heat exchanger.
    * - ``ground_hx_capacity_insufficient``
      - The ground heat exchanger cannot supply the evaporator duty at any
        approach temperature the search admits.
      - Reduce the request, or enlarge the borefield or its flow.

.. _operating-range:

Checking the standard conditions first: ``operating_range()``
=============================================================

Before a simulation is set up, ``operating_range()`` asks a machine the
standard test conditions of its kind and returns one row per condition:
whether the compressor runs (``runs``), whether it delivers the nameplate
duty (``meets_request``) or a reduced one (``capacity_clamped == "max"`` with
its ``capacity_binding``), the ``failure_reason`` of a point it does not run
(``compressor_min_speed`` with ``Q_min [W]`` for a request the speed floor
delivers more than), its ``cop_sys [-]``, and the limit in the words of the
:ref:`warnings <operating-limit-warning>` (``limit``). Every family has the
method and the table has the same columns for all of them
(``tmhp.standard_conditions.COLUMNS``).

.. code-block:: python

   import tmhp

   hp = tmhp.AirSourceHeatPumpBoiler(ref="R32")
   table = hp.operating_range()
   print(table[["condition", "T_tank_w [°C]", "runs", "meets_request", "capacity_binding", "failure_reason"]])
   for line in table["limit"].dropna():
       print(line)

The default conditions follow the names and temperatures of EN 14511-2 (rating
conditions) and EN 14825 (part-load conditions); the ground-loop cooling point
follows ISO 13256-1. The source side comes first: ``A`` outdoor air (dry bulb),
``B`` brine and ``W`` water entering the heat pump; then the water leaving it
(boilers) or the indoor air (space heat pumps). Each is requested at the
nameplate duty ``hp_capacity``.

.. list-table::
    :header-rows: 1
    :widths: 14 30 56

    * - Family
      - Conditions
      - Basis
    * - ASHPB
      - A7/W35, A2/W35, A-7/W35, A7/W55, A2/W55, A-7/W55, A-10/W55, A-15/W55
      - EN 14511-2 standard rating (A7/W35, A7/W55) and application rating
        conditions; A-7 is EN 14825 condition A, A-10 the operation limit of
        the average climate (``tmhp.standard_conditions.AIR_TO_WATER``)
    * - ASHP
      - A7/20, A2/20, A-7/20, A-15/20 (heating); A35/27 (cooling)
      - EN 14511-2 standard rating (A7/20, A35/27) and application rating
        conditions (``AIR_TO_AIR``)
    * - GSHPB
      - B0/W35, B0/W55, B-5/W45
      - EN 14511-2 brine-to-water conditions (``BRINE_TO_WATER``)
    * - WSHPB
      - W10/W35, W10/W55
      - EN 14511-2 water-to-water conditions (``WATER_TO_WATER``)
    * - GSHP
      - B0/20 (heating), B25/27 (cooling)
      - EN 14511-2 brine-to-air heating; ISO 13256-1 ground-loop cooling
        (``BRINE_TO_AIR``)

**Which model input a standard temperature is.** The outdoor air is ``T0``
and its standard wet bulb, where one is given, the outdoor humidity
``RH_out`` (the frost correction). The brine or source water entering the heat
pump is ``T_source`` of GSHPB and WSHPB; GSHP has no such argument (its source
is the fluid leaving the borefield, the state ``T_bhe_f_out``), so its
conditions are solved with ``T_bhe_f_out`` at the brine temperature. A GSHP
with ground-flow control solves its source from the borehole wall instead, so
no brine temperature can be imposed and ``operating_range()`` refuses it
(``ValueError``) rather than report a condition it did not solve. The indoor
air is ``T_a_room``.

The ``W55`` of a boiler condition is the water *leaving* the heat pump, which
is not an input of the boiler models: their sink is the tank water
``T_tank_w`` entering the plate condenser. The table hands a boiler the water
EN 14511 enters with — the leaving water less the standard's rise, 5 K up to
45 °C, 8 K at 55 °C, 10 K at 65 °C
(:func:`tmhp.standard_conditions.en14511_water_rise`) — and, for
``AirSourceHeatPumpBoiler``, the flow that carries the duty at that rise; the
liquid-source boilers run at their rated circulation flow. It prints both
temperatures (``T_load_side [°C]`` and ``T_tank_w [°C]``). Near a limit the
rise can decide whether a point runs. ``sink_offset_K`` replaces it: the
water enters that much below the leaving water at the rated circulation flow,
and ``sink_offset_K=0`` solves the tank water at the named temperature, the
stricter case of a tank held at 55 °C:

.. code-block:: python

   import tmhp

   hp = tmhp.AirSourceHeatPumpBoiler(ref="R32")
   leaving = hp.operating_range()                 # EN 14511: water enters the rise below the leaving water
   tank = hp.operating_range(sink_offset_K=0.0)   # tank water at the named temperature
   print(leaving[["condition", "T_tank_w [°C]", "runs", "failure_reason"]])
   print(tank[["condition", "T_tank_w [°C]", "runs", "failure_reason"]])

**Part load and other conditions.** A condition is a
``tmhp.StandardCondition``; ``at_part_load`` asks it at a share of the
nameplate duty, and a list of one's own replaces the defaults. The ``inputs``
column holds the keyword arguments each row was solved with, so a row can be
reproduced with ``hp.analyze_steady(**row["inputs"])``.

.. code-block:: python

   import tmhp
   from tmhp.standard_conditions import AIR_TO_WATER

   hp = tmhp.AirSourceHeatPumpBoiler()
   mine = tmhp.StandardCondition("A-2/W45", "heating", -2.0, 45.0, outdoor_wet_bulb_C=-3.0)
   table = hp.operating_range([AIR_TO_WATER[0].at_part_load(0.3), mine])
   row = table.iloc[0]
   print(row["Q_request [W]"], row["failure_reason"], row["Q_min [W]"], row["cop_sys [-]"])

**Quiet, and the model is unchanged.** The solves issue no
``OperatingLimitWarning`` (the ``limit`` column is the text a warning would
carry) and they do not use up the once-per-model notice of a later
``analyze_steady`` call. Each condition is solved on a shallow copy of the
model, so what a solve writes on the model stays on the copy.

**Why it is a method and not part of construction.** It solves the cycle at
every condition, which costs far more than building an air-source model.
Measured on an Apple-silicon Mac, each in a fresh process, median of three
(2026-11-15; other jobs shared the machine, so read them as orders of
magnitude):

.. list-table::
    :header-rows: 1
    :widths: 30 14 20 20 16

    * - Model (default constructor)
      - Conditions
      - Construction
      - ``operating_range()``
      - Ratio
    * - ASHPB (R290)
      - 8
      - 5.6 ms
      - 0.036 s
      - 6 ×
    * - ASHPB, ``ref="R32"``
      - 8
      - 5.9 ms
      - 0.41 s
      - 69 ×
    * - ASHP
      - 5
      - 3.9 ms
      - 0.12 s
      - 30 ×
    * - GSHPB
      - 3
      - 207 ms
      - 0.007 s
      - 0.03 ×
    * - WSHPB
      - 2
      - 6.5 ms
      - 0.006 s
      - 0.9 ×
    * - GSHP
      - 2
      - 219 ms
      - 0.015 s
      - 0.07 ×

The air-source models would be built 6 to 70 times more slowly, and a sweep
that builds a model per point would pay that every time, for a check most
callers make once.

What triggers each value
========================

These are implementation details and may shift between releases —
treat the values themselves as the stable contract, not the
mechanism. Expand the cards below for the trigger conditions and
the recommended lever to pull when you hit each one.

.. dropdown:: ``none`` — everything converged
    :icon: check-circle
    :color: success

    Both the inner HX loop and the outer SciPy optimiser hit
    their success criteria. The result dict is fully populated
    and ``converged`` is ``True``.

    **No action needed.** This is the common path on a well-sized
    system at moderate ambient.

.. dropdown:: ``hx_not_converged`` — HX residual exceeded tolerance
    :icon: alert
    :color: warning

    The HX residual didn't drop below tolerance inside the inner
    iteration, but the cycle still produced a state. Only GSHP's
    ``analyze_steady`` returns that state, as an approximation; ASHPB,
    GSHPB, WSHPB, ASHP and every ``analyze_dynamic`` row report an
    off-mode row with zero heat and power. ``converged`` is ``False`` so
    you can filter rows downstream. A boiler reports it only when no
    smaller duty runs: otherwise it runs at the largest duty its source
    heat exchanger carries (``capacity_clamped == "max"``).

    **What to do.** Treat ``converged`` as the source of truth
    for "trust this row?" decisions. If the rate of
    ``hx_not_converged`` is uncomfortably high, oversize the
    affected HX (design ε-NTU or area) so the iteration has
    more headroom near phase boundaries. On ASHPB, ``failure_detail``
    says which fan limit the outdoor coil fails at (see above).

.. dropdown:: ``optimizer_failed`` — SciPy didn't satisfy its own criteria
    :icon: alert
    :color: warning

    The outer SciPy optimiser exited with ``success == False``.
    The cycle still has a state at the optimiser's best
    ``dT_ref_evap``, just not a provably optimal one. GSHP
    ``analyze_steady`` returns that state; ASHPB, GSHPB, WSHPB, ASHP and
    every ``analyze_dynamic`` row report an off-mode row instead.

    **What to do.** Where numbers are returned they are reasonable but not
    optimisation-grade — fine for most aggregations, suspect for
    point-comparison work. Wider initial bounds on
    ``dT_ref_evap`` usually clears this.

.. dropdown:: ``cycle_invalid`` — cycle was infeasible at this point
    :icon: x-circle
    :color: danger

    ``_calc_state`` found no cycle -- the cycle evaluation failed
    numerically -- or returned a non-dict, at the
    requested ``T_tank_w`` / ``T0`` / ``Q_ref_tank`` — or, for the
    boilers, returned a state that is not an operating point (see
    ``failure_detail`` above). The model falls back to off-mode
    placeholders (``E_cmp = 0``, ``Q_ref_tank = 0``).

    In the GSHPB and WSHPB cycle search a numerical failure is
    ``ValueError`` (CoolProp, SciPy), ``RuntimeError`` (a SciPy root
    finder out of iterations) or ``ArithmeticError``
    (``FloatingPointError`` under ``np.errstate``, ``OverflowError``,
    ``ZeroDivisionError``). The WSHPB counts any of them in one cycle
    evaluation as an approach without a cycle; the GSHPB counts a
    ``ValueError`` the same way and ends the search with
    ``optimizer_failed`` on the other two. Either way the step gets a ``failure_reason``. Any
    other exception (``KeyError``, ``TypeError``, ``AttributeError``,
    ...) is a code error: it propagates and is not reported as a
    ``failure_reason``.

    **What to do.** Usually the requested duty is unreachable
    for the given geometry. Consider increasing the design
    ε-NTU, fan flow, or condenser area; or accept that the
    operating point is genuinely off-limits and let the
    off-mode row stand.

.. dropdown:: ``pr_above_max`` — pressure ratio above the envelope
    :icon: x-circle
    :color: danger

    The final operating point needs a compressor pressure ratio
    above ``PR_cycle_max`` (checked by
    :func:`tmhp.compressor_envelope.check_pr_envelope`). The model
    falls back to off-mode placeholders and says so in its
    ``OperatingLimitWarning`` (the ratio it reached, where the solve left
    one, next to ``PR_cycle_max``). Nothing is printed to standard output.

    **What to do.** Reduce the lift (lower ``T_tank_w`` or raise the
    source temperature), or raise ``PR_cycle_max`` if a higher
    single-stage ratio is acceptable for your compressor.

.. dropdown:: ``discharge_temp_above_max`` — discharge temperature above the limit
    :icon: x-circle
    :color: danger

    The solved operating point (boilers) or every candidate the search
    tried (ASHP, GSHP) discharges above ``T_dis_max`` even with the suction
    superheat at 0 K and the suction quality at ``x_suction_min``, and no
    smaller duty brings it inside -- nor a larger one (ASHP and the boilers'
    ``analyze_steady``: a request refused only at low speed is below the
    smallest duty that runs, ``compressor_min_speed``). A point the control
    *does* hold runs with
    ``discharge_control == True``; its ``dT_ref_superheat [K]`` and
    ``x_ref_cmp_in [-]`` say how. The defaults are compressor protection settings
    (:mod:`tmhp.compressor_envelope`). The share of the compressor input that
    leaves the shell instead of reaching the gas is that of the one compressor
    the default maps were measured on (:doc:`/validation/defaults`). With the
    default maps the default 15 kW R32 boiler runs at pressure ratios 8.3 and
    10.9 at A−7/W65 and A−15/W65, and it discharges at
    172 and 196 °C uncontrolled there; the control holds 150 °C with a suction
    quality of 0.97 and 0.93. At low speed the efficiency falls and the
    discharge runs hotter: the same boiler at −20 °C against a 60 °C tank
    holds the limit at suction quality 0.9 down to 2.2 kW (16 rev/s) and not
    below, and at
    −25 °C against 55 °C a small request is refused for the discharge
    temperature while larger ones are refused for the pressure ratio. Real
    units at such conditions use injection (liquid or vapour) or two-stage
    compression, which the single-stage cycle does not describe.

    **What to do.** Treat the point as outside the single-stage envelope.
    For a sensitivity study, ``T_dis_max=None`` removes the discharge limit;
    a different protection setting is ``T_dis_max=<°C>``, a wetter
    allowed suction ``x_suction_min=<x>`` (``None`` switches the control off).

.. dropdown:: ``condensing_temp_above_max`` — condensing pressure above the envelope
    :icon: x-circle
    :color: danger

    The compressor would have to discharge at a pressure above the top of
    its envelope (``T_cond_max``, stated as the saturation temperature of
    that pressure). For a boiler this is a tank too hot for the refrigerant:
    the cycle condenses at the tank temperature plus the tank heat
    exchanger's approach, and the unit reduces its duty as the tank
    approaches the limit (``capacity_binding == "condensing_temperature"``)
    until even the minimum-speed duty condenses above it. In a dynamic run
    the thermostat normally stops the heat pump before that: an upper set
    point above the tank temperature the envelope allows at the nameplate
    duty is capped there at construction (``UserWarning``,
    ``T_tank_w_setpoints_requested``). A called step past that cut-out -- a
    stratified tank whose coil-side water is hotter than the sensor, a
    minimum run time -- runs at the reduced duty or is an off row with this
    reason.

    **What to do.** Choose an upper set point the refrigerant reaches
    (``T_cond_max`` less the condenser approach at the nameplate duty,
    ``hp_capacity / K_tank_hx``), or a refrigerant with a higher limit (R290, R134a). For a
    compressor with a different high-pressure rating give its own
    ``T_cond_max=<°C>``; ``None`` removes the limit for a sensitivity
    study. A zeotropic blend is judged at its dew point: R407C reaches the
    65 °C limit when the cycle's own (bubble-point) condensing temperature
    is 61.2 °C.

.. dropdown:: ``t_cond_below_t_in`` — condensing below the water inlet (ASHPB)
    :icon: x-circle
    :color: danger

    Inside ``_calc_state`` the condensing temperature
    ``T_cond_K <= T_tank_w_K``, so the condenser cannot heat the water.
    The cycle returns no state and the model falls back to off-mode
    placeholders.

    **What to do.** Usually the optimiser probed an evaporating
    temperature that is too low for the tank temperature. Move the
    operating point away from the tank temperature or check the
    tank-loop inputs.

.. dropdown:: Ground-coupled reasons
    :icon: alert
    :color: warning

    ``pressure_ratio_limit``, ``compressor_min_speed``,
    ``compressor_max_speed``, ``compressor_capacity_limit``,
    ``compressor_speed_limit``, ``load_hx_capacity_insufficient`` and
    ``ground_hx_capacity_insufficient`` come from the ground-coupled
    solve (see the table above). In all of them the requested duty is
    reported as *not met*: heat and power are zero and COP is ``NaN``.

    **What to do.** Check the compressor speed band against the request
    (``*_min_speed``/``*_max_speed``), or enlarge the heat exchanger that
    the name points at (``load_hx_*`` or ``ground_hx_*``).

Off-mode fallback
=================

When ``failure_reason`` is ``"cycle_invalid"``, ``"pr_above_max"``,
``"discharge_temp_above_max"``, ``"condensing_temp_above_max"`` or
``"t_cond_below_t_in"`` — and, for WSHPB and for GSHPB outside the
ground-coupled path, for every reason other than ``"none"`` — the
steady-state path
substitutes an off-mode result and reports it in one
``tmhp.OperatingLimitWarning`` (:ref:`operating-limit-warning`):
``hp_is_on = False``, all power and duty fields zeroed. In
``analyze_dynamic`` every called-but-unsolved step of ASHPB, GSHPB and
WSHPB becomes the same kind of off-mode row. This keeps
``analyze_dynamic`` rows aligned (one row per step, regardless of
feasibility) so the resulting DataFrame is safe to vectorise over.

Where this is defined in the code
=================================

The diagnostic flag is set inside ``analyze_steady`` for the five
core models, and per step inside ``analyze_dynamic`` for ASHPB, GSHPB
and WSHPB. See the docstrings under:

- :doc:`../models/ashpb`
- :doc:`../models/gshpb`
- :doc:`../models/wshpb`
- :doc:`../models/ashp`
- :doc:`../models/gshp`
