==========
Compressor
==========

Every compressor-based model -- :class:`tmhp.AirSourceHeatPump`,
:class:`tmhp.GroundSourceHeatPump`, :class:`tmhp.AirSourceHeatPumpBoiler`,
:class:`tmhp.GroundSourceHeatPumpBoiler`, :class:`tmhp.WaterSourceHeatPumpBoiler`
and the composed variants built on them -- derives rated speed and refrigerant
mass flow from one physical *reference state*:

* ``rps_rated`` identifies the nominal-capacity operating point and the reported
  speed ratio, ``n* = rps / rps_rated``. The compressor maps are evaluated at
  the shaft speed itself in rev/s, not at that ratio (see the compressor
  below);
* ``m_dot_ref_rated`` normalizes the refrigerant-side ground-HX resistance,
  ``m_dot_ref / m_dot_ref_rated`` (``variable_ground_hx_UA=True``).

The constructor builds that state from the inputs every model already needs,
so ``hp_capacity`` and the refrigerant are enough:

.. code-block:: text

    hp_capacity
       -> V_cmp_ref            (given, or capacity-scaled default)
       -> rating condition     (family standard, or rated_condition=...)
       -> rps_rated            Q_model(rps) = hp_capacity
       -> m_dot_ref_rated      refrigerant mass flow of the same state
       -> normal simulation

.. code-block:: python

    from tmhp import GroundSourceHeatPump

    hp = GroundSourceHeatPump(hp_capacity=8000, variable_ground_hx_UA=True)
    hp.rps_rated                    # solved rated speed [rev/s]
    hp.m_dot_ref_rated              # solved rated refrigerant flow [kg/s]
    hp.reference_state.cop          # load duty / compressor input at rating
    hp.rated_condition.standard     # which rating point was used

Capacity-only initialization constructs a representative compressor; it does
not identify the exact manufacturer compressor.

When manufacturer compressor data are unavailable, ``V_cmp_ref`` is estimated
from the nominal heat-pump capacity and the refrigerant
(:func:`tmhp.default_inputs.estimate_displacement`, every family), and the
estimate is kept in ``default_input_estimates``. The rated compressor
speed and the refrigerant mass flow of the reference state are then solved
self-consistently at the model's rating condition.

What each symbol means
======================

.. list-table::
    :header-rows: 1
    :widths: 22 78

    * - Symbol
      - Meaning (identical in every model)
    * - ``hp_capacity``
      - Rated capacity: load-side duty at the rating condition.
    * - ``V_cmp_ref``
      - Compressor swept displacement [m3/rev].
    * - ``rps_rated``
      - Speed that delivers ``hp_capacity`` at the rating condition.
    * - ``rps_min`` / ``rps_max``
      - Hardware/control speed limits. ``rps_rated`` is generally *not*
        ``rps_max``: rated capacity is not maximum capacity. An omitted
        ``rps_max`` is ``max(120, 1.5 × rps_rated)`` rev/s, set once the
        rated speed is solved; the rated speed itself is
        searched up to 150 rev/s.
    * - ``m_dot_ref_rated``
      - Refrigerant mass flow of the same reference state.

Explicit values always win. ``V_cmp_ref``, ``rps_rated`` and
``m_dot_ref_rated`` given to the constructor are used as they are; only the
ones left as ``None`` are solved. With an explicit ``rps_rated`` and no
``m_dot_ref_rated``, the reference state is solved as it is without one: the
speed that delivers ``hp_capacity`` at the rating condition is searched for,
and ``m_dot_ref_rated`` is the mass flow at that speed. ``rps_rated`` stays as
given and does not enter that solve, so the derived mass flow does not depend
on it: the default ``AirSourceHeatPumpBoiler`` solves 57.69 rev/s and
0.04471 kg/s, and with ``rps_rated`` 40 or 80 rev/s its ``m_dot_ref_rated``
is the same 0.04471 kg/s. Where that state cannot be solved,
``m_dot_ref_rated`` stays ``None`` and a ``RuntimeWarning`` says why.

The compressor of every model is described by three maps fitted to 134
measured points of one 46 cm³ R290 scroll (:mod:`tmhp.compressor_efficiency`):
the volumetric efficiency ``eta_v`` and the overall efficiency ``eta_ov``
(electrical input at the inverter), each a function of the pressure ratio,
the shaft speed in rev/s and the evaporating temperature, and the heat-loss
share ``f_loss``, a function of the pressure ratio and the shaft speed
only. No isentropic or electromechanical
efficiency is defined. A model takes no efficiencies of its own: a target
machine is matched by scaling the maps, with ``compressor_scale`` (a
:class:`~tmhp.compressor_efficiency.CompressorMapScale`) or a scale fitted to
a catalogue by :func:`tmhp.calibrate_compressor`. The reference solve
evaluates the scaled maps at each candidate shaft speed.

Rating conditions
=================

The constructor uses a reference point to size the compressor. A simulation
can use different temperatures and loads. The reference calculation uses
dry air coils and the density at the rating inlet temperature
(:class:`tmhp.heat_exchanger.AirCoilSide`,
:func:`tmhp.air_properties.air_density`).

For boilers, **W55 means water leaving the condenser at 55 °C**.
At the default circulation flow, the rated duty raises the water
temperature by 5 K, so ``rated_condition.load.T_in_C`` is 50 °C.
With another plate flow the inlet is the specified outlet minus
``hp_capacity / (m_dot_w_rated × c_w)``. A coil with no circulation
(``m_dot_w_rated=0``) works against tank water at 55 °C.

.. list-table::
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

The full-duty W55 rows of ``operating_range()`` use a separate convention.
ASHPB sets a flow for an 8 K rise, with water entering at 47 °C. GSHPB
and WSHPB keep their rated flow and use a 50 °C inlet by default. See
:doc:`/tutorials/standard-conditions` for the operating conditions.

Secondary flows are each model's own rated flows (``dV_*_fan_a_ref``,
``ground_flow_ref_lpm``, ``dV_b_f_lpm``) and both heat exchangers use their
rated UA. The ground-loop points of GSHP (heating) and GSHPB are brine points:
the liquid enters at 0 °C and leaves below it. The reference state is a sizing
calculation and is solved there whatever ``source_fluid`` is, with the density
and heat capacity of that liquid for the source stream
(``HXSide(..., rho_cp=fluid.rho * fluid.cp)``) -- the heat capacity rate the
model's own cycle uses, so the cycle run at the rating point returns the rated
speed. The rating temperature is that of the liquid *entering the heat pump*;
the models' steady solves take the liquid as it leaves the ground and add the
loop pump's heat (0.085 K at the default sizing) on the way in. With the
default flow, which is sized for a 3 K loop difference of the liquid in the
loop, a glycol and a water loop have the same heat capacity rate and the same
rated speed. *Running* the model at such a
point needs an antifreeze, which the default loop liquid of both models is
(25 % ethylene glycol); a loop declared as water is refused there
(:ref:`source-fluid`). A manufacturer or user rating point replaces the
standard one:

.. code-block:: python

    from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler

    AirSourceHeatPump(rated_condition={"mode": "heating"})   # ISO 5151 H1
    AirSourceHeatPumpBoiler(rated_condition={"source_T_C": 2.0, "load_T_C": 50.0})

The mapping accepts ``mode``, ``source_T_C``, ``load_T_C`` and ``standard``.
For boilers, ``load_T_C`` specifies the water outlet. The 50 °C example
above therefore gives a 45 °C inlet at the default flow. You can also
pass a complete :class:`tmhp.reference_state.RatingCondition` with
the heat exchanger inlets already set.

How it is solved
================

At the rating point the load-side duty is ``hp_capacity``, so the load-side
saturation temperature follows from that heat exchanger directly. In heating,
the solver tries actual speeds inside ``[rps_min, rps_max]``. At each speed it
closes the source evaporator's mass-flow and heat-exchanger balance, then solves
``Q_cond(rps) - hp_capacity = 0`` over evaluable speed intervals. This avoids
assuming condenser duty increases from the minimum speed: raw speed-dependent
efficiencies can produce a decreasing segment and multiple mass-flow branches.
In cooling, the known evaporator duty fixes mass flow and speed, then an outer
root closes the source condenser. Every efficiency is evaluated at the actual
candidate speed, and both final heat-exchanger balances are verified. The solve uses
fixed rated UA: variable ground-HX UA needs ``m_dot_ref_rated``, which is what
is being solved for, so it is activated only afterwards. Each object solves
once; identical machines share a cached result.

The interval search refines a bounded set of actual, finite evaluations; invalid
points split a bracket rather than supplying extrapolated duties. A scaled map
whose valid range (``eta_v > 0``, ``0 < eta_ov <= 1``, ``0 <= f_loss < 1``) is met only in a
narrow band of speeds can still evade this finite search. An error saying
that no finite balance could be bracketed reports that search limitation; it
does not prove that every state of the scaled maps is physically infeasible.
Declare the supported speed interval or supply an explicit rated speed and
refrigerant mass flow when such a scale requires a narrower search. When every
speed the heating search sampled gives a finite balance and all of them
deliver more, or all less, than the rated capacity, the error says that
instead (the rated capacity "was not reached at any of the N speeds sampled",
with the smallest or largest duty sampled); the same caveat applies to a
scaled map.

When it fails
=============

A rated capacity the machine cannot reach is an inconsistent machine
definition, not a numerical event. With ``rps_rated`` omitted, the
constructor raises :class:`tmhp.reference_state.ReferenceStateError` (a
``ValueError``) whose message starts with ``reference_capacity_inconsistent``
when

* the speed needed is outside ``[rps_min, rps_max]`` (``[rps_min, 150]``
  when ``rps_max`` is omitted) -- typically a
  displacement that does not match the capacity, e.g. a low-pressure fluid
  such as R600a on the displacement of the R32 machine
  (``AirSourceHeatPumpBoiler(ref="R600a", V_cmp_ref=45e-6)`` delivers at most
  9,359 W of its 15 kW at the speeds the search samples from ``rps_min``,
  15 rev/s, to 150 rev/s; with ``rps_max=250`` it reaches 15 kW at
  205.4 rev/s and builds; the default displacement follows the refrigerant,
  203 cm³/rev for R600a, and builds);
* the rating point requires a supercritical condenser,
* the rated heat exchangers cannot carry the rated duty.

Boilers also check the delivery set point before solving the reference
state. For example, ``AirSourceHeatPumpBoiler(ref="R744")`` raises
``ValueError`` during construction because the default 40 °C delivery
temperature exceeds the CO₂ critical temperature of about 31 °C.

The speed is never clamped onto a bound: that would deliver a different
capacity and silently redefine the machine. Supply ``V_cmp_ref``,
``rps_rated`` or a reachable ``rated_condition``. With an explicit
``rps_rated`` an unreachable rating point only leaves ``m_dot_ref_rated``
unset (with a ``RuntimeWarning``), which matters only if
``variable_ground_hx_UA=True``.

The pressure-ratio envelope (``PR_cycle_min`` / ``PR_cycle_max``) and the
discharge-temperature limit ``T_dis_max`` are operating limits and are not
imposed on the rating point; ``reference_state.pressure_ratio`` reports the
ratio. The condensing limit ``T_cond_max`` is imposed: a rating point that
condenses above it (an undersized condenser, e.g. a 16 K tank-coil approach
with R410A at W55) raises ``ReferenceStateError`` with the condensing
temperature and the limit, because the nameplate capacity cannot be defined
at a pressure the compressor is not built for. Enlarge the condenser, give
the ``T_cond_max`` of the actual compressor, or pass ``T_cond_max=None``.

Compressor efficiency baseline and speed
========================================

All five heat-pump models close the compressor with three quantities of the
default maps of :mod:`tmhp.compressor_efficiency` (coefficient set
``ossorio-r290-2026-11-30``: one R290 scroll, the same maps for every
refrigerant and compressor; :doc:`/validation/compressor-maps`): the volumetric
efficiency ``eta_v``, the overall efficiency ``eta_ov`` and the heat-loss share
``f_loss``::

    m_dot      = V_cmp_ref rho_1 eta_v N
    E_cmp      = m_dot (h_2s - h_1) / eta_ov
    Q_cmp_loss = f_loss E_cmp
    h_2        = h_1 + (E_cmp - Q_cmp_loss) / m_dot

``eta_ov`` is fitted on the power of compressor and inverter together, so the
compressor input is that at the inverter, with no separate drive model. No
isentropic or electromechanical efficiency is defined: the discharge enthalpy
follows from the energy balance, and it may lie below the isentropic one when
the heat loss is large. A model takes no efficiencies of its own; its only
compressor input is ``compressor_scale``, a
:class:`tmhp.compressor_efficiency.CompressorMapScale` of level factors
(``k_v``, ``k_ov``, ``k_f``) and shape factors of the ``eta_ov`` map
(``delta_N``, ``w_N``, ``delta_r``, ``w_r``). An evaluated quantity outside
its range -- ``eta_v > 0``, ``0 < eta_ov <= 1``, ``0 <= f_loss < 1``
-- makes the operating point infeasible; nothing is clipped.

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

The maps take the shaft speed ``rps`` [rev/s] as an absolute speed; nothing is
read relative to ``rps_rated``. When omitted, the reference state solves the
speed delivering ``hp_capacity`` and its ``m_dot_ref_rated`` at the family's
rating condition (`Rating conditions`_). Explicit rated speed and
refrigerant flow remain available. The reference solve does not change
``rps_min``; an omitted ``rps_max`` is derived from the rated speed it finds
(see the operating envelope in :doc:`/results/operating-limits`).

The maps carry the domain of their fitting data (a
:class:`tmhp.compressor_efficiency.MapDomain`: the speeds 30–110 rev/s and the
convex hull of the measured points in pressure ratio and evaporating
temperature). Outside it the maps are followed as they are -- nothing is held,
clamped or refused there -- and ``efficiency_extrapolated(scale, PR, rps,
T_evap_C)`` reports whether a point lies outside it (the ``eta_ov`` map at its
scaled coordinates).

GSHP solves speed using ``m_dot = V_cmp_ref * rho_suction * eta_v * rps`` at
each speed candidate, with the discharge enthalpy of the energy balance
before calculating heat duty. The shell heat loss stays outside the
refrigerant heat balance. The capacity clamp returned by the shared speed
solver reports actual delivered duty. Coupled ground-flow operation rejects
clamped points that cannot meet the requested duty. Its failed points retain
unavailable COP/power semantics.

An omitted GSHP displacement takes the same capacity-based default as the
other models; a displacement you give is used as given.

The efficiency models describe compressor modulation, not cycling losses or
on-off duty averaging.

At the pressure-ratio floor, GSHP recomputes permitted subcooling from the
projected condenser temperature and its physical sink approach. Rejected trial
approaches therefore cannot change the refrigerant liquid state at identical
projected conditions. Coupled optimization explicitly includes the ground-HX
duty-equality boundary at the PR floor.

Discharge-temperature control
=============================

The stages of the control and its inputs (``T_dis_max``, ``x_suction_min``)
are listed in :doc:`/results/operating-limits`.

Wet suction is a homogeneous two-phase state at the evaporating pressure
(:func:`tmhp.refrigerant.calc_ref_state`, ``x_suction``): the evaporator outlet
is two-phase, so the evaporator duty is ``m_dot (h_1 - h_4)`` with the wet
``h_1``; the swept mass flow uses the homogeneous density
``1 / (x v_g + (1 - x) v_l)``; the isentropic work is that of the two-phase
state. The cycle balance (condenser = evaporator + refrigerant work) closes
exactly. The default efficiency forms were fitted to dry-suction data; using
them for wet suction is an approximation (its size is discussed below). The quality floor is set per refrigerant
(``X_SUCTION_MIN``), and a number passed as ``x_suction_min`` takes precedence
over it. Every value is 0.9, without a quantitative
basis and not a reliability limit: two-phase suction is an experimentally used
way to hold R32 discharge temperature (Wang et al., ICEC 2014, paper 1595;
Zheng et al., IRACC 2016, paper 1766; Seong et al., Appl. Sci. 2017), and the
published sources put a bound anywhere from quality 0.75 (a Daikin
patent's reliability rating for R32) to 0.84--0.91 (where the refrigerant flow
of a 3.5 kW R32 unit collapsed). Running results report
``dT_ref_superheat [K]``, ``x_ref_cmp_in [-]`` and ``discharge_control``
(bool), the same names in all five families; the invariant suite allows a wet
suction only on a controlled row and only down to ``x_suction_min``. Every
discharge comparison uses the tolerance ``DISCHARGE_TOL_K`` = 0.01 K.

The suction state at the limit is not searched with full cycle solves. At
fixed suction and condensing pressure the discharge enthalpy follows from the
suction state and the compressor's ``eta_ov`` and ``f_loss`` alone, so the
suction state whose discharge is ``T_dis_max`` is first computed from the
fluid properties with the efficiencies of the state just solved; the cycle is then solved there, and
the estimate corrected with the efficiencies that solve returned (it moves with
the compressor speed, which a denser, wetter suction lowers). Two or three
cycle solves close the control to 1e-5 K of the limit, and a point still above
the limit at ``x_suction_min`` is recognised with one. Root finding on full
cycle solves is kept as the fallback for a fluid without a property state or
a candidate where a proposed suction state has no cycle.

Known limit: the control itself is an assumption. Neither its order
(superheat to 0 K, then suction quality, then a smaller duty), nor stopping at
the driest suction state that meets ``T_dis_max``, nor bounding the wet
suction by its quality has been confirmed against a manufacturer's control.
One patent describes a similar order (Daikin, US 6,581,397 B1, FIG. 10) without
naming the compressor type or the test; units also hold a discharge or
discharge-superheat target with the expansion valve, and compressor makers
bound liquid return by the oil or shell superheat rather than by the suction
quality.

Known limit: no efficiency penalty for wet suction. A controlled point uses
the default efficiency maps unchanged, which is optimistic. Liquid in a
compressor's suction or compression chambers raises the compression power and
lowers the compressor efficiency, by an amount that depends on the heat
exchanged with the liquid and that is partly recovered in practice through
cooler oil and walls (Dutta, Yanagisawa & Fukuta, Int. J. Refrig. 24
(2001) 577--587, for a scroll). No relation between suction quality and
compression efficiency was found that could be applied to an unspecified
compressor without a new input, so none is applied. The default maps do not
see a wet suction at all: they take the pressure ratio, the speed and the
evaporating temperature, so a wet suction changes the efficiency only through
the operating point it leads to.

How much such a penalty would change is not measured with the default maps.
On the default boiler with R32 the control acts at full duty: it delivers its full
15 kW at A−7 and A−10 against a 55 °C tank and at A−15 against a 50 °C tank,
with suction qualities of 0.971, 0.950 and 0.934. A penalty would therefore
act on points that run at full duty (an inference; not measured).

.. _discharge-control-against-catalogues:

The control against the catalogues
----------------------------------

Discharge control acts on 18 of the 153 catalogue points of the scored ASHPB
units. It
reduces superheat alone on 2 points, including 1 with R410A. The 16 wet-suction
points all use R32, with suction quality from 0.937 to 1.000. One wet-suction
point falls short of its published duty and is not evaluated.
The other 15 average +3.4 % COP bias against the catalogue. The 2 points with
reduced superheat average −6.0 %, and the 128 scored points without control
average +1.0 %. These groups cover different operating conditions and units,
so their biases describe agreement with the catalogues at those points.
See :doc:`/validation/ashpb-parity` (*Capacity*) for the errors by control state.

Real units can limit discharge temperature by reducing suction superheat,
using two-phase suction or injection where supported, and reducing compressor
speed. For example, Panasonic lists 8.7 kW at −15 °C outdoors and 60 °C leaving
water for its nominal 12 kW WH-MXC12J9E8. The model meets that published duty
with wet suction. The wet-suction stage stays enabled by default. Its quality
floor is a model input for a controller whose suction state is unspecified.

Answering a point outside the envelope
======================================

How each family answers a point the control cannot hold:

* **ASHP, GSHP** — the candidate is rejected inside the operating-point
  search, like a pressure-ratio ceiling, and the search moves to a smaller
  lift if one carries the duty. A request that no candidate carries either
  runs at a smaller duty, delivered short with ``capacity_clamped == "max"``
  and ``capacity_binding`` naming the limit, or is off with a
  ``failure_reason``. The smaller duty need not be the largest one that runs,
  and a request can be off although a smaller duty runs. A request can also be
  refused for being too *small*: at low speed the efficiency falls and the
  discharge runs hotter, so a duty can be refused while a larger one runs. No
  larger duty is run in its place (:mod:`tmhp.min_capacity`), as described for
  the boilers below.

  For ASHP, :ref:`ashp-part-load` states the outcomes for a refused request,
  among them a cooling request with a room humidity just under the ceiling,
  which can run at the ceiling, a little above the request. As for ASHPB
  below, the control also acts on a candidate whose coils do not carry the
  cycle, so the coil margins the search reads are those of the controlled
  cycle.
* **ASHPB outdoor-approach search** — a candidate outside the envelope (after
  the control) ranks after every solved candidate, including one short of the
  request at ``rps_max``, and before an unphysical state, a coil that cannot
  carry the duty and no cycle; within that tier it is graded by how far
  outside it is *at the control's last stage* (the suction at
  ``x_suction_min``), so the search moves to the smaller lift that may be
  inside. The control also acts on a candidate whose coil does not carry the
  cycle, so the band of approaches the fan can serve is that of the
  controlled cycle: wet suction adds to the evaporator duty (about 100 W of
  15 kW), which moves the band's lower edge up by a few hundredths of a
  kelvin, and above the band the control runs out at ``x_suction_min``.
* **ASHPB, GSHPB, WSHPB** (``analyze_steady``) — the solved operating point is
  checked after :func:`tmhp.dynamic_context.unphysical_cycle_detail`. A
  request with no operating point for a reason a smaller duty cures -- the
  discharge limit, the pressure-ratio ceiling, the source heat exchanger's
  range (:func:`tmhp.compressor_envelope.duty_reduction_binding`) -- is retried at
  80/60/40/25/10 % and the boundary is bisected to 1 % of the request; the
  duty this search finds is returned with ``capacity_clamped == "max"``,
  ``capacity_binding`` naming the limit active at that point -- the
  pressure-ratio ceiling, then the speed ceiling ``rps_max`` (``"compressor"``,
  when the returned point already runs at it), then the limit the next larger
  duty ran into (``compressor_envelope._reduced_binding``; see
  :doc:`/results/failure-reasons`), ``Q_max [W]`` and
  ``Q_request [W]``. The limits are not monotone in the duty, so the duty
  the search finds need not be the largest one that runs. If it finds
  none the off state carries the request's own
  reason (``condensing_temp_above_max`` instead when the smallest duty tried
  condenses above the limit, as every larger one then does),
  also for a request refused from *below* by the discharge limit:
  at a large lift the compressor efficiency falls towards low speed, the
  discharge runs hotter there, past ``T_dis_max`` even at
  ``x_suction_min``, and such a request has no operating point; no larger
  duty is run in its place (:mod:`tmhp.min_capacity`). The search for the
  smallest duty that runs above a refused one
  (:func:`tmhp.compressor_envelope.raise_duty_within_envelope`: 5 to 200 % of
  the nameplate from the bottom, the boundary bisected to 0.5 %) serves only
  the boilers' tank control, which needs the smallest duty that runs. The
  range that runs can be narrow: the 15 kW R32 boiler at A−20 against a
  60 °C tank runs from about 1.7 kW, where its speed floor sets the least
  duty, to 4.45 kW, where the pressure-ratio ceiling holds it.
  The limits are not monotone in the duty together: above the duties
  that run the pressure ratio or the heat exchanger refuses, below them the
  discharge temperature does (at low speed the efficiency falls). So when no
  rung runs, two neighbouring rungs refused for different reasons are
  bisected by reason, which finds a running range narrower than the ladder
  spacing (R1234yf at A−15 against a 65 °C tank: a 15 kW request runs at
  3.61 kW, below the 25 % rung, held by the pressure ratio). Three short
  cuts keep "no duty runs" cheap: a request refused by the pressure ratio,
  or by a coil short at full airflow, has its 10 % rung solved first, and if
  that is refused the same way nothing in between is tried (those limits
  only tighten with the duty); a rung at which every approach has the
  compressor on its speed floor ends the ladder (smaller requests are the
  same cycles); and a request with no cycle at all is not reduced.
* **Boiler dynamic steps** answer the same way. Each step solves its cycle
  once (at the mean tank temperature of its run, see
  :func:`tmhp.dynamic_context.resolve_step_operation`): held by the control
  if possible, otherwise at the duty the same search finds, whose heat then
  sets the run time and the step-average rates (the tank reaches its upper
  bound later); a step for which the search finds no duty that runs is an
  off step with the reason. The start-temperature retry of that function applies the same
  reduction. A step that needs the reduction costs one cycle solve per
  ladder rung and bisection point.
