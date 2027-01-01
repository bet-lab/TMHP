.. index:: ! compressor speed, ! compressor efficiency

==========
Compressor
==========

A capacity and a refrigerant are enough to build a machine. The constructor
takes the displacement a compressor of that capacity usually has and finds the
speed at which it delivers the capacity at the rating condition: the *rated
speed*. The speed limits then give the smallest and the largest duty.

.. chart:: xy-chart
   :data: compressor-sizing
   :name: compressor-sizing-chart
   :alt: Duty and COP of the 15 kW ASHPB over the shaft speed at A7/W55, for displacements of 63, 84 and 112 cm³ per revolution. The default 84 cm³ delivers 15 kW at 57 rev/s, 4.4 kW at 15 rev/s and 27.6 kW at 120 rev/s. The smaller compressor needs 76 rev/s for 15 kW and the larger one 43 rev/s.

   The default 15 kW ASHPB (air-to-water) at its rating condition, 7 °C outdoor air
   and water leaving at 55 °C, with its own displacement of 84 cm³ per revolution
   and with a quarter less and a third more. A point is the rated speed. The
   curves run from ``rps_min`` to ``rps_max``.

A larger displacement delivers the same capacity at a lower speed. It raises
both ends of the range: more duty at the ceiling, and a larger duty at the floor,
below which the unit is off. With the default displacement the machine of the
chart runs from 4.4 to 27.6 kW. At other temperatures the range is another one,
and other limits than the speed can end it: :doc:`/results/operating-limits` shows
it for the five default machines.

From the capacity to the machine
================================

1. **Displacement**, ``V_cmp_ref``. The one you give, or the one the catalogue of
   an inverter rotary compressor has for this capacity and refrigerant
   (:func:`tmhp.default_inputs.estimate_displacement`; :doc:`/validation/defaults`
   gives its error). An estimate is kept in ``default_input_estimates``.
2. **Rating condition.** The standard of the model family, or your
   ``rated_condition`` (`Rating conditions`_).
3. **Rated speed**, ``rps_rated``. The speed at which this compressor delivers
   ``hp_capacity`` there.
4. **Rated refrigerant flow**, ``m_dot_ref_rated``. The flow of the same state.

The state of steps 3 and 4 is the compressor's *reference state*. The machine it
gives is a representative one: a capacity does not identify a product.

.. code-block:: python

    from tmhp import GroundSourceHeatPump

    hp = GroundSourceHeatPump(hp_capacity=8000)
    print(hp.V_cmp_ref * 1e6)  # 24.1 cm³
    print(hp.rps_rated)  # 41.4 rev/s
    print(hp.m_dot_ref_rated)  # 0.0295 kg/s
    print(hp.reference_state.cop)  # 6.37

The COP of the reference state is the load duty over the input of the compressor alone.

What each symbol means
======================

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 22 78

    * - Symbol
      - Meaning
    * - ``hp_capacity``
      - Rated capacity: the load-side duty at the rating condition.
    * - ``V_cmp_ref``
      - Swept displacement of the compressor [m³/rev].
    * - ``rps_rated``
      - Speed that delivers ``hp_capacity`` at the rating condition. Results
        report the speed as a share of it, ``n_star [-]``.
    * - ``rps_min``, ``rps_max``
      - Speed limits: 15 rev/s and, where you give none,
        ``max(120, 1.5 × rps_rated)``. Rated capacity is not maximum
        capacity: every default machine turns faster than its rated speed.
    * - ``m_dot_ref_rated``
      - Refrigerant flow of the reference state. It scales the
        refrigerant-side resistance of the ground exchanger under
        ``variable_ground_hx_UA=True`` and has no other use.

They mean the same in every model. A value you give is used as it is; only what you leave
out is solved.

.. dropdown:: Giving the rated speed and leaving the refrigerant flow out

    With an explicit ``rps_rated`` and no
    ``m_dot_ref_rated``, the reference state is solved as it is without one: the
    speed that delivers ``hp_capacity`` at the rating condition is searched for,
    and ``m_dot_ref_rated`` is the mass flow at that speed. ``rps_rated`` stays as
    given and does not enter that solve, so the derived mass flow does not depend
    on it: the default ``AirSourceHeatPumpBoiler`` solves 57.32 rev/s and
    0.04476 kg/s, and with ``rps_rated`` 40 or 80 rev/s its ``m_dot_ref_rated``
    is the same 0.04476 kg/s. Where that state cannot be solved,
    ``m_dot_ref_rated`` stays ``None`` and a ``RuntimeWarning`` says why.

Rating conditions
=================

The rating condition only sizes the compressor. A simulation can use any
temperatures and loads.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 12 12 22 22 32

    * - Family
      - Mode
      - Source inlet
      - Default load inlet
      - Standard
    * - ASHP
      - cooling
      - outdoor air 35 °C
      - indoor air 27 °C
      - ISO 5151:2017 T1 (heating: H1, 7 °C / 20 °C)
    * - GSHP
      - cooling
      - ground-loop liquid 25 °C
      - indoor air 27 °C
      - ISO 13256-1:2021 ground-loop (heating: 0 °C / 20 °C)
    * - ASHPB
      - heating
      - outdoor air 7 °C
      - water 50 °C
      - EN 14511-2:2022 A7/W55
    * - GSHPB
      - heating
      - brine 0 °C
      - water 50 °C
      - EN 14511-2:2022 B0/W55
    * - WSHPB
      - heating
      - water 10 °C
      - water 50 °C
      - EN 14511-2:2022 W10/W55

**W55 means water leaving the condenser at 55 °C.** At the default circulation
flow the rated duty warms the water by 5 K, so it enters at 50 °C.

A rating point of a manufacturer, or your own, replaces the standard one:

.. code-block:: python

    from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler

    # ISO 5151 H1
    AirSourceHeatPump(rated_condition={"mode": "heating"})
    # outdoor air 2 °C, water leaving at 50 °C
    AirSourceHeatPumpBoiler(
        rated_condition={"source_T_C": 2.0, "load_T_C": 50.0}
    )

The mapping accepts ``mode``, ``source_T_C``, ``load_T_C`` and ``standard``. For a
boiler ``load_T_C`` is the water outlet, so the water of this example enters at
45 °C.

.. dropdown:: What else is fixed at the rating point

    **Exchangers and flows.** Both heat exchangers have their rated UA and the
    secondary flows are the model's rated ones (``dV_*_fan_a_ref``,
    ``ground_flow_ref_lpm``, ``dV_b_f_lpm``). Air coils are dry and take the density
    of the air at the rating inlet (:class:`tmhp.heat_exchanger.AirCoilSide`,
    :func:`tmhp.air_properties.air_density`).

    **Water side of a boiler.** With another plate flow the water enters at the
    outlet temperature minus ``hp_capacity / (m_dot_w_rated × c_w)``. A coil without
    circulation (``m_dot_w_rated=0``) works against tank water at 55 °C.

    **Ground loop.** The rating temperature is that of the liquid *entering the
    heat pump*. The steady solves of the models take the liquid as it leaves the
    ground and add the heat of the loop pump on the way in (0.085 K at the
    default sizing). The heating point of GSHP and the point of GSHPB are brine
    points: the liquid enters at 0 °C and leaves below it. The reference state is
    solved there whatever ``source_fluid`` is, with the density and the heat
    capacity of that liquid, so the cycle run at the rating point returns the
    rated speed. The default flow gives a glycol loop and a water loop the same
    heat capacity rate, and with it the same rated speed. *Running* the model at
    such a point needs an antifreeze, which the default loop liquid is; a loop
    declared as water is refused there (:ref:`source-fluid`).

    **A complete condition.** ``rated_condition`` also takes a
    :class:`tmhp.reference_state.RatingCondition` with the inlets of the exchangers
    already set.

    **Not the same as** ``operating_range()``. Its full-duty W55 rows use a separate
    convention. ASHPB sets a flow for an 8 K rise, with water entering at 47 °C.
    GSHPB and WSHPB keep their rated flow and use a 50 °C inlet by default. See
    :doc:`/tutorials/standard-conditions` for the operating conditions.

Compressor efficiency baseline and speed
========================================

The compressor of every model is described by three maps fitted to 134
measured points of one 46 cm³ R290 scroll (:mod:`tmhp.compressor_efficiency`):
the volumetric efficiency ``eta_v`` and the overall efficiency ``eta_ov``
(electrical input at the inverter), each a function of the pressure ratio,
the shaft speed in rev/s and the evaporating temperature, and the heat-loss
share ``f_loss``, a function of the pressure ratio and the shaft speed
only. With the shaft speed :math:`N`, the suction density :math:`\rho_1` and the
enthalpies before (1) and after (2) compression, they give

.. math::

    \begin{aligned}
    \dot m &= V_{cmp}\,\rho_1\,\eta_v\,N
      && \text{refrigerant flow} \\
    E_{cmp} &= \dot m\,(h_{2s} - h_1)\,/\,\eta_{ov}
      && \text{electrical input} \\
    h_2 &= h_1 + (1 - f_{loss})\,E_{cmp}\,/\,\dot m
      && \text{discharge gas}
    \end{aligned}

The input is that of the inverter: there is no separate drive model. The heat
:math:`f_{loss}\,E_{cmp}` leaves through the shell and does not reach the
refrigerant (``Q_cmp_loss [W]``).

No isentropic or electromechanical efficiency is defined. A model takes no
efficiencies of its own: a target
machine is matched by scaling the maps, with ``compressor_scale`` (a
:class:`~tmhp.compressor_efficiency.CompressorMapScale`) or a scale fitted to
a catalogue by :func:`tmhp.calibrate_compressor`.
:doc:`/tutorials/calibrate-compressor` shows how.

The maps take the speed in rev/s and not as a share of ``rps_rated``. Two
compressors that deliver the same duty at different speeds therefore differ in
efficiency: the three of the chart deliver their 15 kW with a COP of 3.12, 3.08
and 3.02, the smallest one with the highest.
:doc:`/concepts/compressor-efficiency` explains the form of the maps and lets
you explore them, and :doc:`/validation/compressor-maps` says what they were
fitted to and where they are weak.

.. dropdown:: The heating of the suction gas inside the shell

    State 1 is the gas at the compressor inlet, with the superheat it has at the
    evaporator outlet (``dT_superheat``): no heat is taken up in the suction line.
    In a compressor whose suction gas cools the motor, the gas warms further inside
    the shell before it reaches the compression chamber. The maps already contain
    that heating. ``rho_1``, ``h_1`` and ``h_2s`` of each fitted point are those at
    the measured suction temperature, so the flow lost because the gas in the
    chamber is thinner is part of ``eta_v``, and the extra work is part of
    ``eta_ov``. Adding the heating to ``dT_superheat`` would count it twice: for R32
    evaporating at 0 °C, 25 K of superheat instead of 5 K lowers the density by
    10.6 %, and ``eta_v`` already has the flow lost that way. The shell heating of
    a particular compressor belongs in its ``compressor_scale``.

.. dropdown:: Outside the measured points

    The maps carry the domain of their data (a
    :class:`tmhp.compressor_efficiency.MapDomain`: the speeds 30–110 rev/s and the
    convex hull of the measured points in pressure ratio and evaporating
    temperature). Outside it they are followed as they are: nothing is held or
    refused there. The result key ``efficiency_extrapolated`` marks such a point.

    An evaluated quantity outside its range -- ``eta_v > 0``, ``0 < eta_ov <= 1``,
    ``0 <= f_loss < 1`` -- makes the operating point infeasible; nothing is clipped.
    The discharge enthalpy may lie below the isentropic one when the heat loss is
    large.

    A scale has level factors (``k_v``, ``k_ov``, ``k_f``) and shape factors of the
    ``eta_ov`` map (``delta_N``, ``w_N``, ``delta_r``, ``w_r``). The domain is then
    checked at the scaled coordinates.

    The maps describe a compressor that runs. They contain no loss of switching it
    on and off.

.. dropdown:: At the pressure-ratio floor and in the coupled ground-flow mode (GSHP)

    At the pressure-ratio floor, GSHP computes the permitted subcooling again
    from the condenser temperature on the floor and the approach of its sink.
    Trial approaches that were rejected therefore cannot change the liquid state
    of the refrigerant. The optimisation of the ground flow includes the boundary
    on which the duty of the ground exchanger closes at the floor.

    The coupled ground-flow mode refuses a point at a speed limit that cannot
    meet the requested duty; its COP and power are then unavailable
    (:doc:`/concepts/shared/ground-flow`).

When it fails
=============

A rated capacity the machine cannot reach is a contradiction in its definition,
so the constructor refuses it. The speed is not moved to a limit instead: that
would build a machine of another capacity. With ``rps_rated`` omitted, the
constructor raises :class:`tmhp.reference_state.ReferenceStateError` (a
``ValueError``) whose message starts with ``reference_capacity_inconsistent``
when

* the speed needed is outside ``[rps_min, rps_max]`` (``[rps_min, 150]``
  when ``rps_max`` is omitted), as with a displacement that does not match the
  capacity or the refrigerant;
* the rating point condenses above the critical point, or above the limit
  ``T_cond_max`` (:ref:`condensing-limit`), as with a condenser that is too small;
* the rated heat exchangers cannot carry the rated duty.

Give a matching ``V_cmp_ref``, a ``rated_condition`` the machine reaches, or
``rps_rated`` itself. With an explicit ``rps_rated`` such a rating point only
leaves ``m_dot_ref_rated`` unset. The pressure ratio and the discharge
temperature are not checked at the rating point; the ratio is
``reference_state.pressure_ratio``.

A request the finished machine cannot run is another matter: the row is off, or
runs at a smaller duty, and says why (:doc:`/results/failure-reasons`). A
machine whose discharge gas gets too hot has two more steps before that:
:doc:`/concepts/shared/discharge-limit`.

.. dropdown:: Three refusals in detail: a small displacement, a small condenser and CO₂

    **Displacement.** R600a has a low pressure and needs a large
    displacement. On the 45 cm³ of
    an R32 machine, ``AirSourceHeatPumpBoiler(ref="R600a", V_cmp_ref=45e-6)`` delivers at most
    9,395 W of its 15 kW at the speeds the search samples from ``rps_min``,
    15 rev/s, to 150 rev/s. With ``rps_max=250`` it reaches 15 kW at
    205.2 rev/s and builds. The default displacement follows the refrigerant: a machine
    with 203 cm³/rev for R600a builds too.

    **Condenser.** An 8 kW R410A boiler with a rating-point LMTD of 16 K in the
    condenser (``LMTD_tank_hx_rated``, 500 W/K) condenses at 68.7 °C at W55, above
    the 65 °C limit of R410A. The error names the condensing temperature and the
    limit. Enlarge the condenser, give the ``T_cond_max`` of the actual compressor,
    or pass ``T_cond_max=None``.

    **CO₂.** Boilers check the delivery set point before the reference state. For example,
    ``AirSourceHeatPumpBoiler(ref="R744")`` raises ``ValueError`` because the default
    delivery temperature of 40 °C lies above the critical temperature of CO₂, about
    31 °C.

How it is solved
================

.. dropdown:: The search for the rated speed

    The load-side duty is known, so the saturation temperature on the load side
    follows from that heat exchanger directly.

    **Heating.** The solver tries speeds inside ``[rps_min, rps_max]``. At each
    speed it closes the mass flow and the balance of the source evaporator, and
    then solves ``Q_cond(rps) - hp_capacity = 0`` over the intervals between
    speeds that have a state. It does not assume that the duty grows with the
    speed from the start: speed-dependent efficiencies can give a falling stretch
    and more than one branch of the mass flow.

    **Cooling.** The known duty of the evaporator fixes mass flow and speed. An
    outer root closes the condenser on the source side.

    Every efficiency is evaluated at the speed tried, and both exchanger balances
    are verified at the end. The rated UA is used throughout: a variable UA of the
    ground exchanger needs ``m_dot_ref_rated``, which is what is being solved for.
    Each object solves once; identical machines share the cached result.

.. dropdown:: When the error says that no finite balance could be bracketed

    The search tries a bounded set of speeds. A scaled map whose valid range is
    met only in a narrow band of speeds can still evade it. The message then
    reports that limitation of the search; it does not prove that the scaled
    maps have no state. Narrow ``rps_min`` and ``rps_max`` to the range the compressor
    supports, or give the rated speed and the refrigerant flow.

    When every speed sampled in heating gives a finite balance and all of them
    deliver more, or all less, than the rated capacity, the error says that
    instead: the rated capacity "was not reached at any of the N speeds sampled",
    with the smallest or the largest duty sampled.
