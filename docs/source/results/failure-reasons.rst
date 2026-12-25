.. index:: ! why is the heat pump off

===============
Failure reasons
===============

``failure_reason`` says why a row is off although the compressor was asked to
run. A unit that runs but delivers less than its request reports ``"none"``
and names the limit in ``capacity_binding`` instead.

.. raw:: html

   <div class="reference-lookup reason-lookup" hidden>
     <label>Value of failure_reason
       <select id="reason-name"></select>
     </label>
     <div class="reason-result" aria-live="polite"></div>
   </div>

.. drawing:: reading-a-row
   :name: reading-a-row
   :alt: Three fields of a row, read in order. A failure_reason other than none: the unit is off because it could not run. With none and hp_is_on False: it is off because it was not asked to run. With hp_is_on True and capacity_clamped "max": it runs below the request, and capacity_binding names the limit. Otherwise it runs and meets the request.

   Read the fields in this order; it holds for steady results and for each
   step of a dynamic run. One row needs a further look: an ASHP asked for a
   room's sensible heat can run short of it without a limit, so compare
   ``Q_unmet [W]`` there.

.. _off-mode-fallback:

What an off row contains
========================

A row with a ``failure_reason`` has ``hp_is_on`` and ``converged`` false, zero
heat and power, and NaN for what needs a running cycle, such as the COP. It
keeps the request and diagnostics such as ``Q_min [W]``. In a dynamic run such
a step puts no heat into the tank and takes none out of the ground. A boiler's
call for heat persists, so the next step tries again.

.. _invalid-input-versus-an-unsolvable-point:

An input outside its physical range gives no row at all. NaN or infinity, a
negative capacity, UA, flow or load, an efficiency outside (0, 1], a
temperature that cannot be °C (a kelvin value such as ``Ts=300``), a lower tank
set point above the upper one, a schedule whose length is not the step count, or
a ``simulation_period_sec`` that ``dt_s`` does not divide raises
``ValueError`` before anything is computed, with the message
``"<name> must be …, got <value>"``. A zero boiler load (``Q_ref_tank = 0``) is
valid and returns the off result with ``failure_reason == "none"``. A nameplate
``hp_capacity`` below 300 W looks like kilowatts typed for watts: the
constructor warns and the model is built as given.

A request above a limit
=======================

An inverter unit asked for more than an operating limit allows does not stop:
its controller lowers the compressor frequency until the limit holds. The
models answer the same way. ``analyze_steady`` and each dynamic step search
smaller duties (:ref:`operating-point-search`) and return the **duty the search
finds**, with ``capacity_clamped == "max"`` and ``Q_max [W]`` the duty
delivered. The limits are not monotone in the duty, so that duty need not be
the largest one that runs.

.. chart:: xy-chart
   :data: request-and-delivery
   :name: request-and-delivery-chart
   :alt: Heat delivered to a 55 °C tank at −12 °C outdoors against the duty requested, for an 8 kW ASHPB. Below 1.1 kW the unit is off. From there to 9.0 kW it delivers the request. Every larger request gets 9.0 kW.

   An 8 kW ASHPB with R290 against a 55 °C tank at −12 °C outdoor air. It
   delivers 8,979 W at ``rps_max`` (120 rev/s) for a request of 12, 20 or
   40 kW alike, with ``capacity_binding == "compressor"``.

:ref:`capacity-binding` lists the values of ``capacity_binding`` with what to
change for each.

**Two kinds of request are not reduced.** The unit is then off:

* any request that a GSHP or GSHPB cannot meet in the coupled ground-flow mode
  or with a given ``ground_flow_lpm`` (:doc:`/concepts/shared/ground-flow`).
  Above the speed ceiling the row has
  ``failure_reason == "compressor_max_speed"``, ``capacity_clamped == "max"``
  and ``capacity_binding`` ``None``;
* a request that fails for a reason a smaller duty does not cure:
  ``cycle_invalid`` in most cases, ``t_cond_below_t_in``,
  ``optimizer_failed``, and ASHPB's ``hx_not_converged`` with
  ``failure_detail == "outdoor_coil_excess_at_min_airflow"``.

.. dropdown:: Which limits a smaller duty cures, and which one the row names

    .. list-table::
        :class: stack-narrow
        :header-rows: 1
        :widths: 32 33 35

        * - The request fails with
          - ``capacity_binding``
          - Why a smaller duty helps
        * - ``condensing_temp_above_max``, or ``cycle_invalid`` without a
            ``failure_detail`` (no cycle: condensing at or above the critical
            point) when the duties that run end on the condensing limit
          - ``"condensing_temperature"``
          - A smaller condenser approach lowers the condensing pressure.
        * - ``discharge_temp_above_max``, or ``cycle_invalid`` with
            ``failure_detail == "discharge_state_undefined"``
          - ``"discharge_temperature"``
          - A smaller condenser approach lowers the condensing pressure and
            with it the discharge temperature.
        * - ``pr_above_max``
          - ``"pressure_ratio"``
          - The condenser and the source heat exchanger both need a smaller
            approach, so the pressure ratio falls.
        * - ``source_fluid_freezing``
          - ``"source_fluid_freezing"``
          - Less heat is taken from the source liquid.
        * - ``hx_not_converged``
          - ``"outdoor_coil"`` (ASHPB), ``"source_heat_exchanger"`` (GSHPB, WSHPB)
          - The source heat exchanger has less heat to absorb.

    ASHP and GSHP also report ``"cycle"``, for a coil at its largest airflow
    and the widest approach the search admits.

    ``capacity_binding`` names the limit that is active at the point returned,
    not where the search stopped, so every request that lands on the same
    point reports the same limit. When more than one is active, the first of
    these names it:

    1. ``"pressure_ratio"``: the point sits on ``PR_cycle_max``.
    2. ``"compressor"``: the point runs at the speed ceiling ``rps_max``. In
       the case above the 40 kW request was first refused by the
       pressure-ratio ceiling, and the row still reports ``"compressor"``. A
       request met at the ceiling without any reduction reports it too.
    3. The limit the next larger duty tried ran into.

    A boiler closes its search to 1 % of the request, ``AirSourceHeatPump`` to
    0.1 % and ``GroundSourceHeatPump`` to 0.5 %. A boiler request refused with
    ``condensing_temp_above_max`` ends exactly on the limit instead; one with
    no cycle at all ends just below it, within that 1 %.

    A boiler refused by a limit that tightens with the duty (the pressure ratio,
    the condensing temperature, an outdoor coil that absorbs too little at its
    largest airflow) tries its smallest duty first, and stops there when such a
    limit refuses it too. Where none of the duties it tries runs and two
    neighbouring ones are refused by opposite limits, the upper by one a smaller
    duty cures and the lower by one a larger duty cures, it bisects between them
    and goes on from the first duty that runs there.

    When the search finds no smaller duty that runs, the result is the off
    state with the request's own ``failure_reason``; a boiler whose smallest
    duty tried condenses above the limit reports ``condensing_temp_above_max``
    instead, since every larger duty does too. With ``T_cond_max=None`` a
    request with no cycle stays a failure: the largest smaller duty would sit
    on the critical point itself, a state no machine runs at.

.. dropdown:: Limits that only reduce the duty

    These three values of ``capacity_binding`` have no ``failure_reason`` of
    their own.

    .. failure-reason:: outdoor_coil
       :models: ASHPB

    .. failure-reason:: source_heat_exchanger
       :models: GSHPB and WSHPB

    .. failure-reason:: cycle
       :models: ASHP and GSHP

.. _each-limit-in-words-and-what-to-do:
.. _what-triggers-each-value:

The values
==========

The meaning and the advice are the words of the warnings
(``tmhp.operating_limits.LIMITS``).

.. _common-to-all-families:

.. failure-reason:: none
   :models: All five models

   No failure. The unit runs, at the request or below it, or it was not asked
   to run.

   Check ``hp_is_on`` to see whether the unit ran and
   ``capacity_clamped == "max"`` for a reduced duty.

.. _a-request-without-an-operating-point-at-the-speed-floor-all-families:
.. _compressor-min-speed:

.. failure-reason:: compressor_min_speed
   :models: All five models

   The row has ``capacity_clamped == "min"`` and
   ``capacity_binding == "compressor"``.

   .. dropdown:: Where it applies, and what ``Q_min [W]`` is

      Steady results of all five families and dynamic steps of ASHP and GSHP
      report this reason. A boiler's tank thermostat controls how long it runs
      in a dynamic step. The model checks the speed floor before the
      source-freezing limit.

      ``Q_min [W]`` is the least delivery at ``rps_min`` that the search of
      this request found (:mod:`tmhp.min_capacity`), in the coupled ground-flow
      solve across all the loop flows tried. For ASHP and GSHP,
      ``Q_unmet [W]`` is the full magnitude of the request.

.. failure-reason:: hx_not_converged
   :models: All five models

   .. dropdown:: When a boiler reports it

      A boiler reports it when its search of smaller duties finds none that
      runs: otherwise it runs at the duty the search finds
      (``capacity_clamped == "max"``). ASHPB reports it at once, without a
      search, when its outdoor coil absorbs more than the cycle takes at the
      smallest airflow (``failure_detail ==
      "outdoor_coil_excess_at_min_airflow"``): a smaller duty makes that worse.
      :ref:`failure-detail` lists the fan limits.

.. failure-reason:: pr_above_max
   :models: All five models

   ``PR_cycle_max`` is 11 by default in every family.

   .. dropdown:: The lower end of the pressure ratio

      A ratio below ``PR_cycle_min`` is not a failure. It is held on the floor
      and the cycle is still solved: a control action of a running machine, so
      nothing is warned or printed. GSHP and ASHPB rows say so with
      ``pr_floor_active``; on every family ``pr_cmp [-]`` then equals
      ``PR_cycle_min``.

.. failure-reason:: discharge_temp_above_max
   :models: All five models

   The unit also reports it for a request that is too *small* for the lift: at
   low speed the efficiency falls and the discharge runs hotter, so a larger
   duty can run where this one does not.

   .. dropdown:: What the control holds, and where it ends: an R32 boiler in the cold

      A point the :ref:`discharge-temperature control <discharge-control-stages>`
      does hold runs with ``discharge_control == True``;
      ``dT_ref_superheat [K]`` and ``x_ref_cmp_in [-]`` say how. With the
      default maps the default 15 kW R32 boiler runs at pressure ratios 7.34
      and 9.61 in the A−7/W55 and A−15/W55 rows of ``operating_range()`` (the
      EN 14511 water boundary: water entering at 47 °C and leaving at 55 °C at
      the nameplate duty), and without the control (``T_dis_max=None``) it
      discharges at 160 and 190 °C there; the control holds 150 °C with a
      suction quality of 0.996 and 0.938. At low speed the efficiency falls and
      the discharge runs hotter: the same boiler against a 55 °C tank at −24 °C
      holds the limit at suction quality 0.90 down to about 1.7 kW (15.7 rev/s)
      and not below, and the pressure ratio caps it at about 3.0 kW. At
      −24.8 °C no duty runs: requests of 0.5 and 1 kW are refused for the
      discharge temperature and those from 1.5 kW for the pressure ratio.

      Real units at such conditions use injection (liquid or vapour) or
      two-stage compression, which the single-stage cycle does not describe.
      For a sensitivity study, ``T_dis_max=None`` removes the limit and
      ``x_suction_min=<x>`` allows a wetter suction (``None`` switches the
      control off). The share of the compressor input that leaves the shell
      instead of reaching the gas is that of the one compressor the default
      maps were measured on (:doc:`/validation/compressor-maps`).

.. failure-reason:: condensing_temp_above_max
   :models: All five models

   For a boiler this is a tank too hot for the refrigerant.
   :ref:`condensing-limit` gives the limit of each refrigerant and the tank
   temperature it allows.

   .. dropdown:: When it is reported

      The condensing temperature is the demand-side temperature plus the
      condenser approach, so a smaller duty lowers it. The reason is reported
      when no duty fits (the tank, room or ground is itself at the limit)
      and for a boiler request with no cycle, its condensing temperature at or
      above the critical point, when a tenth of the request is refused by the
      condensing limit. Where a tenth of it is also at or above the critical
      point, the request is ``cycle_invalid``.

      In a dynamic run the thermostat normally stops the heat pump before the
      limit, because an upper set point above the envelope is capped at
      construction. A called step past that cut-out (a stratified tank whose
      coil-side water is hotter than the sensor, or a minimum run time) runs
      at the reduced duty or is an off row with this reason.
      ``T_cond_max=None`` removes the limit for a sensitivity study.

.. _liquid-source-families-gshp-gshpb-wshpb:

.. failure-reason:: source_fluid_freezing
   :models: GSHP, GSHPB and WSHPB

   The limit is −8.0 °C for the default 25 % ethylene glycol of GSHP and GSHPB
   and 3 °C for the default water of WSHPB (:ref:`source-fluid`).

   ``failure_detail`` is ``"source_inlet_below_limit"`` when the liquid already
   reaches the heat pump below the limit, and ``"source_outlet_below_limit"``
   when it leaves below it even at the compressor's lowest speed.

.. failure-reason:: cycle_invalid
   :models: All five models

   .. dropdown:: What counts as no cycle, and what is an error in the code

      In the GSHPB and WSHPB cycle search a numerical failure is
      ``ValueError`` (CoolProp, SciPy), ``RuntimeError`` (a SciPy root finder
      out of iterations) or ``ArithmeticError`` (``FloatingPointError`` under
      ``np.errstate``, ``OverflowError``, ``ZeroDivisionError``). The WSHPB
      counts any of them in one cycle evaluation as an approach without a
      cycle; the GSHPB counts a ``ValueError`` the same way and ends the search
      with ``optimizer_failed`` on the other two. Any other exception
      (``KeyError``, ``TypeError``, ``AttributeError``, ...) is a code error:
      it propagates and is not reported as a ``failure_reason``.

.. _ashpb-only:

.. failure-reason:: t_cond_below_t_in
   :models: ASHPB

   It takes precedence over ``pr_above_max`` and ``cycle_invalid``.

.. failure-reason:: optimizer_failed
   :models: ASHP, ASHPB, GSHPB and WSHPB

.. _ground-coupled-solve-path-gshp-and-gshpb-with-an-active-ground-loop:

.. failure-reason:: compressor_max_speed
   :models: GSHP and GSHPB with a coupled or given :doc:`ground flow </concepts/shared/ground-flow>`

   The row has ``capacity_clamped == "max"`` although the unit is off.

.. failure-reason:: pressure_ratio_limit
   :models: GSHP and GSHPB with a coupled or given :doc:`ground flow </concepts/shared/ground-flow>`

   It replaces ``cycle_invalid`` when the last pressure-ratio check hit one of
   the two bounds.

.. failure-reason:: load_hx_capacity_insufficient
   :models: GSHP and GSHPB with a coupled or given :doc:`ground flow </concepts/shared/ground-flow>`

.. failure-reason:: ground_hx_capacity_insufficient
   :models: GSHP; GSHPB with a coupled or given :doc:`ground flow </concepts/shared/ground-flow>`

.. failure-reason:: compressor_capacity_limit
   :models: GSHP and GSHPB with a coupled or given :doc:`ground flow </concepts/shared/ground-flow>`

.. failure-reason:: compressor_speed_limit
   :models: GSHP and GSHPB with a coupled or given :doc:`ground flow </concepts/shared/ground-flow>`

Curve-fit GSHP (``GroundSourceHeatPumpEmpirical``)
--------------------------------------------------

The curve-fit ground-source model has no ``analyze_steady``. Each
``system_update()`` call sets ``failure_reason``, ``failure_detail``,
``converged`` and ``capacity_clamped`` as attributes of the model, and uses two
values of its own besides ``none``.

.. dropdown:: ``outside_curve_domain`` and ``not_converged``

    Either value leaves the unit off for the step: no heat, compressor or pump
    power, no load on the borehole, ``COP`` and ``COP_sys`` NaN and
    ``converged == False``.

    .. failure-reason:: outside_curve_domain
       :models: ``GroundSourceHeatPumpEmpirical``

       The entering air, or the entering water once it has converged, is
       outside the fitted range of the EquationFit curves
       (``GSHP_EQFIT_DOMAIN`` in ``tmhp.cop``). ``failure_detail`` names the
       variable and its value.

       Read ``failure_detail``: it names the mode, the variable (``w`` the
       entering air, ``x`` the entering water), its value and the fitted range.
       The entering water follows the borehole length, the ground temperature
       ``T_g`` and the load history; a change that brings a value above the
       range back inside can take one below it further out, so run again after
       each change. The entering air is ``T_a_room``, checked as dry-bulb in
       heating and as the wet-bulb at 50 % relative humidity in cooling.
       Otherwise use ``GroundSourceHeatPump``, which solves the refrigerant
       cycle instead of reading fitted curves.

    .. failure-reason:: not_converged
       :models: ``GroundSourceHeatPumpEmpirical``

       The loop fluid temperature did not settle against the borehole response
       within 20 iterations (to 0.01 K at the borehole inlet).

       Treat the step of the curve-fit model as unsolved, and report a
       condition that fails repeatedly.

.. _failure-detail:

Failure details
===============

``failure_detail`` names the check that rejected a point, where there is one.
Boilers include it in steady results only, GSHP in steady and dynamic results.
It is ``None`` when no detail applies.

.. dropdown:: Values with ``cycle_invalid`` and with the ASHPB's ``hx_not_converged``

    .. list-table::
        :class: stack-narrow
        :header-rows: 1
        :widths: 37 25 38

        * - ``failure_detail``
          - With ``failure_reason``
          - Means
        * - ``duty_or_power_undefined``
          - ``cycle_invalid``
          - Delivered heat or compressor power is non-finite or not positive.
        * - ``discharge_state_undefined``
          - ``cycle_invalid``
          - The compressor discharge temperature or enthalpy is non-finite,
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
            flow. A smaller ``LMTD_ou_rated`` (a larger coil), a larger
            ``dV_fan_a_max``, or a smaller request moves the point into range.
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

    The checks of an accepted cycle are in
    ``tmhp.dynamic_context.unphysical_cycle_detail``.

.. _how-to-branch-on-it:

Checking a run in code
======================

The four outcomes, in four hourly steps of the default ASHP at −10 °C outdoors:

.. code-block:: python

   import tmhp

   ashp = tmhp.AirSourceHeatPump()
   df = ashp.analyze_dynamic(
       4 * 3600,
       3600,
       Q_r_iu_schedule=[0, -500, -3000, -9000],
       T0_schedule=[-10] * 4,
   )
   keys = ["Q_ref_iu [W]", "failure_reason", "capacity_clamped"]
   print(df[keys].round(0))

   # asked to run, but off
   failed = df["failure_reason"] != "none"
   # ran below the request
   short = df["hp_is_on"] & (df["capacity_clamped"] == "max")

.. code-block:: text

      Q_ref_iu [W]        failure_reason capacity_clamped
   0           0.0                  none              NaN
   1           0.0  compressor_min_speed              min
   2        3000.0                  none              NaN
   3        4955.0                  none              max

``df["hp_is_on"]`` alone selects the steps with heat and power. ``failed`` and
``short`` select those to look into, and their counts are in
``df.attrs["operating_limits"]``.

.. _operating-limit-warning:

Being told: ``OperatingLimitWarning``
=====================================

A reason in a result key is easy to miss, so the models also say it, in one
warning category: ``tmhp.OperatingLimitWarning``, a ``UserWarning``. The run
above ends with one, which counts both steps and says what to do.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 22 78

    * - Where
      - What is reported
    * - ``analyze_steady``
      - One warning for the final result of a call that leaves the unit off
        with a ``failure_reason`` or delivers less than asked. It names the
        request, the duty delivered, the limit with its value, and what removes
        it. The trial solves of a call never warn.
    * - ``analyze_dynamic``
      - One warning at the end of the run: the steps stopped and the steps
        reduced, by reason, and what that left unserved.
    * - Construction
      - A boiler whose upper set point is above what its compressor reaches
        says so once; the set points are capped (:ref:`condensing-limit`).
    * - Hot water
      - ``tmhp.dhw.DHWUnmetWarning`` (a subclass): a run delivered less hot
        water than its draw schedule asked for (:ref:`hot-water-service`).

A steady warning is issued **once per model and limit**, so a sweep of
thousands of points prints a handful of lines. Every row still carries its
``failure_reason``, ``capacity_clamped`` and ``capacity_binding``. A standard
filter changes that:

.. code-block:: python

   import warnings
   import tmhp

   # stop at the first
   warnings.simplefilter("error", tmhp.OperatingLimitWarning)
   # report every point
   warnings.simplefilter("always", tmhp.OperatingLimitWarning)
   # report none
   warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)

``tmhp.operating_limits.reset_notices(model)`` starts over for a model.

.. dropdown:: Totals of a run, and of rows collected from ``step()``

    ``step()`` does not warn. ``summarize_operating_limits`` gives its rows the
    same totals from a data frame and its time step [s]. For the run above:

    .. code-block:: python

       import tmhp

       limits = tmhp.summarize_operating_limits(df, 3600)
       # the same as df.attrs["operating_limits"]

       # called but did not run
       print(limits["off_steps [-]"], limits["off_reasons"])
       # ran below the request
       print(limits["limited_steps [-]"], limits["limited_bindings"])

    ``tmhp.simulation_summary.print_operating_limit_summary(df, dt_s)`` prints
    them, and ``tmhp.operating_limits.warn_if_operating_limited(df, dt_s, who,
    model)`` gives a frame of ``step()`` rows the report ``analyze_dynamic``
    gives.

.. _where-this-is-defined-in-the-code:

``operating_range()`` reports these limits, in the same words, at the standard
test conditions of a machine before a simulation is set up: see
:doc:`/tutorials/standard-conditions`.
