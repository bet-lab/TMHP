===============
Failure reasons
===============

Read ``failure_reason`` together with ``hp_is_on``, ``converged`` and
``capacity_clamped``. A unit can run below the requested duty or remain
off without reporting a failure.

.. raw:: html

   <div class="reference-lookup reason-lookup" hidden>
     <label>Value of failure_reason
       <select id="reason-name"></select>
     </label>
     <div class="reason-result" aria-live="polite"></div>
   </div>

.. container:: reference-links

   `The values`_
   `How to branch on it`_
   :ref:`Standard conditions <operating-range>`
   :doc:`Result keys </results/result-keys>`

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

``analyze_steady`` reports why a requested point could not be solved.
The first two tables cover the five model families: ASHPB (air-to-water),
GSHPB, WSHPB, ASHP (air-to-air) and GSHP. The others cover specific models and
the ground-coupled solve path.

Common to all families
----------------------

.. list-table::
    :class: reason-index
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result
    * - ``none``
      - No failure. The unit may be running at full or reduced duty, or intentionally off.
      - A running unit reports cycle values. An off row has zero output and NaN COP.
    * - ``hx_not_converged``
      - A heat exchanger could not carry the duty within the allowed
        flows and approach temperatures. Boilers report this reason when
        their search of smaller duties finds none that runs, and ASHPB also
        at once when its outdoor coil absorbs more than the cycle takes at
        the smallest airflow (``failure_detail ==
        "outdoor_coil_excess_at_min_airflow"``), which a smaller duty makes
        worse.
      - Off row with zero heat and power, NaN COP and ``converged == False``.
    * - ``optimizer_failed``
      - The operating-point search failed to converge.
      - Off row with zero heat and power, NaN COP and ``converged == False``.
    * - ``cycle_invalid``
      - The cycle itself was infeasible at the requested
        operating point, or the solved cycle is not an operating
        point (``failure_detail`` says which check rejected it). The
        model falls back to off-mode (``E_cmp = 0``,
        ``Q_ref_tank = 0``).
      - Off row with zero heat and power, and NaN COP.
    * - ``pr_above_max``
      - The compressor pressure ratio exceeded ``PR_cycle_max``
        (default 11 for every family, the single-stage scroll limit). The
        single-stage envelope is rejected rather than clamped, so no cycle
        state is produced. Reported instead of ``cycle_invalid`` when the
        last pressure-ratio check was a ceiling violation. A boiler
        request above the ceiling for which the search of smaller duties
        finds one that runs is not a failure (see *A request above a
        limit* below).
      - Off row with zero heat and power, and NaN COP.
    * - ``discharge_temp_above_max``
      - The compressor discharge temperature exceeds ``T_dis_max``
        (default 150 °C for R32, 135 °C for every other refrigerant;
        ``T_dis_max=None`` switches the check off) even under the
        discharge-temperature control (suction superheat down to 0 K, then
        wet suction down to ``x_suction_min``, by default 0.9 for every
        refrigerant), at the requested duty and at every smaller
        duty the model tried. A
        request for which the search finds a *smaller* duty that runs is not
        a failure: it returns that duty with ``capacity_clamped == "max"`` and
        ``capacity_binding == "discharge_temperature"``. A dynamic boiler step
        does the same: it runs at the reduced duty (its run time and
        step-average heat follow from it) and is an off step with this reason
        only when the search finds no duty that runs.
        The other limits a smaller duty cures are answered the same way (see
        *A request above a limit* below). A request that is only too *small*
        (at a large lift the efficiency falls towards low speed and the
        discharge runs hotter there, while a larger duty runs) has no
        operating point either. The unit reports this reason even when
        a larger duty would run (:mod:`tmhp.min_capacity`).
      - Off row with zero heat and power, and NaN COP.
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
        or ground is itself at the limit — and for a boiler request with no
        cycle, its condensing temperature at or above the critical point,
        when a tenth of the request is refused by the condensing limit.
        Where a tenth of it is also at or above the critical point, the
        request is ``cycle_invalid``.
      - Off row with zero heat and power, and NaN COP.

.. _compressor-min-speed:

A request without an operating point at the speed floor (all families)
----------------------------------------------------------------------

.. list-table::
    :class: reason-index
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result
    * - ``compressor_min_speed``
      - At ``rps_min`` the compressor delivers more than the request at
        every operating point the search tried (:mod:`tmhp.min_capacity`).
        The model checks for this before testing the source-freezing limit.
      - Off row with zero heat and power, NaN COP, ``capacity_clamped == "min"``
        and ``capacity_binding == "compressor"``. ``Q_min [W]`` is the least
        delivery found. For ASHP and GSHP, ``Q_unmet [W]`` is the full
        magnitude of the request.

This applies to steady results for all five families and to dynamic steps
for ASHP and GSHP. The search determines ``Q_min [W]`` for each request.
A boiler's tank thermostat still controls how long it runs in a dynamic step.

Liquid-source families (GSHP, GSHPB, WSHPB)
-------------------------------------------

.. list-table::
    :class: reason-index
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result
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
      - Off row with zero heat and power, and NaN COP.

ASHPB only
----------

.. list-table::
    :class: reason-index
    :header-rows: 1
    :widths: 25 35 40

    * - Value
      - Means
      - Result
    * - ``t_cond_below_t_in``
      - The condensing temperature was at or below the tank/loop inlet
        water temperature, so heat cannot flow to the water at that
        operating point. Takes precedence over ``pr_above_max`` and
        ``cycle_invalid`` when it is the reason the cycle returned no
        state.
      - Off row with zero heat and power, and NaN COP.

Ground-coupled solve path (GSHP and GSHPB with an active ground loop)
---------------------------------------------------------------------

When the ground loop is solved jointly with the cycle (the ground-flow and
approach solvers in ``ground_flow_control``), a point that cannot be met is
returned as a *failed requested point*: ``converged == False``,
``hp_is_on == False``, heat and power columns set to ``0.0`` and COP columns
``NaN``. The common values above can also appear. For
``compressor_min_speed``, ``Q_min [W]`` is the least delivery at ``rps_min``
across all the loop flows tried.

.. list-table::
    :class: reason-index
    :header-rows: 1
    :widths: 30 70

    * - Value
      - Means
    * - ``pressure_ratio_limit``
      - The cycle was invalid and the last pressure-ratio check hit
        ``PR_cycle_min`` or ``PR_cycle_max``. It replaces ``cycle_invalid``
        in this path. (An envelope rejection keeps its own reason:
        ``discharge_temp_above_max`` or ``condensing_temp_above_max``.)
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

Curve-fit GSHP (``GroundSourceHeatPumpEmpirical``)
--------------------------------------------------

The curve-fit ground-source model has no ``analyze_steady``. Each
``system_update()`` call sets ``failure_reason``, ``failure_detail``,
``converged`` and ``capacity_clamped`` as attributes of the model, and
uses two values of its own besides ``none``:

.. list-table::
    :class: reason-index
    :header-rows: 1
    :widths: 25 25 25 25

    * - Value
      - Means
      - Result
      - Next step
    * - ``outside_curve_domain``
      - The entering air, or the entering water once it has converged,
        is outside the fitted range of the EquationFit curves
        (``GSHP_EQFIT_DOMAIN`` in ``tmhp.cop``). ``failure_detail`` names the
        variable and its value.
      - The unit is off for the step: no heat, compressor or pump power,
        no load on the borehole, ``COP`` and ``COP_sys`` NaN and
        ``converged == False``.
      - Read ``failure_detail``: it names the mode, the variable (``w``
        the entering air, ``x`` the entering water), its value and the
        fitted range. The entering water follows the borehole length, the
        ground temperature ``T_g`` and the load history; a change that
        brings a value above the range back inside can take one below it
        further out, so run again after each change. The entering air is
        ``T_a_room``, checked as dry-bulb in heating and as the wet-bulb
        at 50 % relative humidity in cooling. Otherwise use
        ``GroundSourceHeatPump``, which solves the refrigerant cycle
        instead of reading fitted curves.
    * - ``not_converged``
      - The loop fluid temperature did not settle against the borehole
        response within 20 iterations (to 0.01 K at the borehole inlet).
      - The same off step as ``outside_curve_domain``.
      - Treat the step of the curve-fit model as unsolved, and report a
        condition that fails repeatedly.

A request above a limit
-----------------------

An inverter unit asked for more than an
operating limit allows does not stop: its controller lowers the compressor
frequency until the limit holds. The exception is a GSHP or GSHPB in the
coupled ground-flow mode, or with a ``ground_flow_lpm`` given to the call
(:doc:`/concepts/shared/ground-flow`): it does not reduce the duty, and a
request above the largest duty leaves it off. In every other case this applies to the boilers (asked for a
fixed duty), to ``AirSourceHeatPump``, which reports the same
``capacity_binding`` names plus ``"cycle"`` for a coil at its largest airflow
and the widest approach the search admits, and to ``GroundSourceHeatPump``,
which reports ``"compressor"``, ``"discharge_temperature"``,
``"condensing_temperature"``, ``"source_fluid_freezing"`` or, when none of
these bounds the duty, ``"cycle"``. So when the requested duty has no operating
point for one of the reasons below, ``analyze_steady`` and each dynamic step
search smaller duties and return the **duty the search finds** (to 1 % of the
request by a boiler, to 0.1 % by ``AirSourceHeatPump`` and 0.5 % by
``GroundSourceHeatPump``), not a failure. The search tries a ladder of smaller
duties and bisects between a rung that runs and a neighbouring rung that does
not (a boiler refused by ``condensing_temp_above_max`` closes that limit
directly, below). A boiler refused
by a limit that tightens with the duty (the pressure ratio, the condensing
temperature, an outdoor coil that absorbs too little at its largest airflow)
tries the smallest rung first and stops there, without trying a smaller
duty, when such a limit refuses it too. Where no rung runs and two neighbouring
rungs are refused by opposite limits, the upper by one a smaller duty cures
and the lower by one a larger duty cures, a boiler bisects between them and
goes on from the first duty that runs there. The limits are not
monotone in the duty, so the duty it finds need not be the largest one that
runs:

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
      - A smaller condenser approach lowers the condensing pressure. For
        ``condensing_temp_above_max`` the duty that condenses on the limit is
        found by a secant on the condensing temperature (three cycle solves),
        not by the ladder. A request with no cycle has no condensing
        temperature to start the secant from: the ladder and the bisection
        close on the limit from below, to 1 % of the request.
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
   (an 8 kW R290 ASHPB against a 55 °C tank at −12 °C outdoor air delivers
   8,968 W at ``rps_max`` (120 rev/s) for a request of 12, 20 or 40 kW alike,
   and reports ``"compressor"`` for all three, although the 40 kW request was
   first refused by the pressure-ratio ceiling);
3. the limit the next larger duty tried ran into -- the search closed on that
   limit's boundary.

``"compressor"`` is also the value for a request met at the speed ceiling
without any reduction. When the search finds no smaller duty that runs, the
result is the off state with the request's own ``failure_reason``; a boiler
whose smallest duty tried condenses above the limit reports
``condensing_temp_above_max`` instead, since every larger duty does too.

Not reduced: ``cycle_invalid`` for any other cause, ``t_cond_below_t_in``,
``optimizer_failed`` and ASHPB's ``hx_not_converged`` with ``failure_detail ==
"outdoor_coil_excess_at_min_airflow"``. Nor is any request of a GSHP or GSHPB
in the coupled ground-flow mode or with a given ``ground_flow_lpm``. A request
above the speed ceiling is then off with
``failure_reason == "compressor_max_speed"``, ``capacity_clamped == "max"`` and
``capacity_binding`` ``None``. A request with no cycle at all is, with the boilers, a
condensing temperature -- the tank temperature plus the condenser approach
the duty needs -- at or above the critical point. With the condensing limit
it is treated as beyond that limit: reduced onto it when a smaller duty runs
and the duties that run end on the limit, reported as
``condensing_temp_above_max`` when a tenth of the request is still above the
limit, and otherwise left as it is. With ``T_cond_max=None`` it stays a
failure: the largest smaller duty would sit on the critical point itself, a
state no machine runs at.

.. _failure-detail:

Failure details
---------------

When available, ``failure_detail`` names the check that rejected the point.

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

Boilers include this key in steady results only. GSHP includes it in
both steady and dynamic results. For ``source_fluid_freezing`` on GSHP,
GSHPB or WSHPB it distinguishes ``source_inlet_below_limit`` from
``source_outlet_below_limit``. When no additional detail applies, the
value is ``None``.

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

The ``analyze_dynamic`` frames of all five models carry a
``failure_reason`` column. A step on which the compressor was not called,
or on which it ran, is ``none``. A step that was
called but whose cycle could not be solved carries the reason and is an
off-mode row: ``hp_is_on == False``, ``converged == False``, zero heat and
power, NaN COP, and no heat into the tank or out of the ground. A boiler's
call for heat persists, so the next step tries again.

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

   import tmhp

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
    :class: limit-index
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
        ASHPB.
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
      - Use a smaller unit or storage that takes the surplus, or lower
        rps_min if the compressor turns slower.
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

``operating_range()`` reports these limits, in the same words, at the standard
test conditions of a machine before a simulation is set up: see
:doc:`/tutorials/standard-conditions`.

What triggers each value
========================

These are implementation details and may shift between releases —
treat the values themselves as the stable contract, not the
mechanism. Expand the cards below for the trigger conditions and
the recommended lever to pull when you hit each one.

.. dropdown:: ``none`` — no failure
    :icon: check-circle
    :color: success

    The unit either ran or was intentionally off. Check ``hp_is_on``
    to tell these apart. A running unit can deliver less than requested
    (``capacity_clamped == "max"``) without reporting a failure.

.. dropdown:: ``hx_not_converged`` — a heat exchanger cannot carry the duty
    :icon: alert
    :color: warning

    The heat exchanger could not transfer the required duty within the
    search limits. The unit stays off with zero heat and power and
    ``converged == False``. A boiler reports it when its search of smaller
    duties finds none that runs: otherwise it runs at the duty the search
    finds (``capacity_clamped == "max"``). ASHPB reports it at once, without
    a search, when its outdoor coil absorbs more than the cycle takes at the
    smallest airflow (``failure_detail ==
    "outdoor_coil_excess_at_min_airflow"``): a smaller duty makes that worse.

    **What to do.** Treat ``converged`` as the source of truth
    for "trust this row?" decisions. If the rate of
    ``hx_not_converged`` is uncomfortably high, oversize the
    affected HX (design ε-NTU or area) so the iteration has
    more headroom near phase boundaries. On ASHPB, ``failure_detail``
    says which fan limit the outdoor coil fails at (see above).

.. dropdown:: ``optimizer_failed`` — operating-point search failed
    :icon: alert
    :color: warning

    The search failed numerically, for example if the SciPy optimiser
    exited with ``success == False``. The unit stays off.

    **What to do.** Treat the point as unsolved and report a condition
    that fails repeatedly.

.. dropdown:: ``cycle_invalid`` — cycle was infeasible at this point
    :icon: x-circle
    :color: danger

    ``_calc_state`` found no cycle -- the cycle evaluation failed
    numerically -- or returned a non-dict, at the
    requested ``T_tank_w`` / ``T0`` / ``Q_ref_tank`` — or, for the
    boilers, returned a state that is not an operating point (see
    ``failure_detail`` above). The model falls back to the off-mode
    row, with zero heat and power (``E_cmp = 0``, ``Q_ref_tank = 0``).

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
    falls back to the off-mode row, with zero heat and power, and says so in its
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
    superheat at 0 K and the suction quality at ``x_suction_min``, and the
    search of smaller duties finds no duty inside the limit. This reason also applies when the
    discharge limit rules out a low-speed request but a larger duty
    would run. A point the control
    *does* hold runs with
    ``discharge_control == True``; its ``dT_ref_superheat [K]`` and
    ``x_ref_cmp_in [-]`` say how. The defaults are compressor protection settings
    (:mod:`tmhp.compressor_envelope`). The share of the compressor input that
    leaves the shell instead of reaching the gas is that of the one compressor
    the default maps were measured on (:doc:`/validation/compressor-maps`). With the
    default maps the default 15 kW R32 boiler runs at pressure ratios 7.40
    and 9.68 in the A−7/W55 and A−15/W55 rows of ``operating_range()`` (the
    EN 14511 water boundary: water entering at 47 °C and leaving at 55 °C at
    the nameplate duty), and without the control (``T_dis_max=None``) it
    discharges at 160 and 191 °C there; the control holds 150 °C with a
    suction quality of 0.994 and 0.936. At low speed the efficiency falls and
    the discharge runs hotter: the same boiler against a 55 °C tank at −24 °C
    holds the limit at suction quality 0.90 down to about 1.7 kW (15.7 rev/s)
    and not below, and the pressure ratio caps it at about 2.9 kW. At
    −24.8 °C no duty runs: requests of 0.5 and 1 kW are refused for the
    discharge temperature and those from 1.5 kW for the pressure ratio. Real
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
    duty is capped there at construction (``OperatingLimitWarning``,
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
    The cycle returns no state and the model falls back to the off-mode
    row, with zero heat and power.

    **What to do.** Check the tank and water-loop temperatures given for
    this point. The condensing temperature is the tank temperature plus the
    condenser approach, so the evaporating side does not cause this.

.. dropdown:: Ground-coupled reasons
    :icon: alert
    :color: warning

    ``pressure_ratio_limit``, ``compressor_max_speed``, ``compressor_capacity_limit``,
    ``compressor_speed_limit``, ``load_hx_capacity_insufficient`` and
    ``ground_hx_capacity_insufficient`` come from the ground-coupled
    solve (see the table above). In all of them the requested duty is
    reported as *not met*: heat and power are zero and COP is ``NaN``.

    **What to do.** Check the compressor speed band against the request
    (``*_min_speed``/``*_max_speed``), or enlarge the heat exchanger that
    the name points at (``load_hx_*`` or ``ground_hx_*``).

Off-mode fallback
=================

When ``failure_reason`` differs from ``"none"``, the unit is off.
``hp_is_on`` and ``converged`` are false, delivered heat and power are zero,
and COP is NaN. The row retains the requested duty and any diagnostics
such as ``Q_min [W]``. A steady call reports the failure in one
``tmhp.OperatingLimitWarning`` (:ref:`operating-limit-warning`). A dynamic run
keeps one row per step and reports the failures together at the end.

Where this is defined in the code
=================================

All five models report ``failure_reason`` in ``analyze_steady`` and in
each step of ``analyze_dynamic``. See the model docstrings.

- :doc:`/models/ashpb`
- :doc:`/models/gshpb`
- :doc:`/models/wshpb`
- :doc:`/models/ashp`
- :doc:`/models/gshp`
