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
on it: the default ``AirSourceHeatPumpBoiler`` solves 57.32 rev/s and
0.04476 kg/s, and with ``rps_rated`` 40 or 80 rev/s its ``m_dot_ref_rated``
is the same 0.04476 kg/s. Where that state cannot be solved,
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
  9,226 W of its 15 kW at the speeds the search samples from ``rps_min``,
  15 rev/s, to 150 rev/s; with ``rps_max=250`` it reaches 15 kW at
  205.2 rev/s and builds; the default displacement follows the refrigerant,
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

.. _fixed-superheat:

Superheat and subcooling
========================

**The suction superheat is fixed.** The vapour leaves the evaporator
``dT_superheat`` above the evaporating temperature (5 K by default) at every
operating point of all five families. This is a unit with an electronic
expansion valve. With a smaller load the valve closes and passes less
refrigerant instead of letting the superheat fall: at part load it can "keep
the superheat stable on the calculated value, for example 5 K" (Bruderer &
Hohl, 2008, section 2.2.2). With a thermostatic valve the superheat follows the
load; the example in the same section is 5.5 K at the smallest load and 11 K at
full load.

The vapour cannot leave hotter than the fluid that heats it, less the smallest
temperature difference of the exchanger, ``dT_hx_min`` (0.5 K). So the
evaporator approach -- the temperature of the entering air, water or
brine minus the evaporating temperature -- has a smallest value,
``dT_superheat + dT_hx_min``: 5.5 K by default.

An exchanger sized for the nameplate duty could carry a small one at a smaller
approach. The unit does not stop there. The valve closes until the superheat
is back, which leaves less liquid in the evaporator; the evaporating
temperature falls, and the area the boiling no longer uses superheats the
vapour. The model runs such a duty at the smallest approach. The compressor
works across a larger lift than the exchanger alone would require, so the COP
at part load is lower than with an evaporator that is fully wetted.

At the smallest approach the exchanger has area to spare. Its balance is then
that it can carry *at least* the duty; everywhere else it carries exactly the
duty. The heat transferred is always the cycle's. :doc:`/results/result-keys`
says how the exchanger's columns read there.

**The liquid subcooling is not controlled.** A valve that holds the superheat
does not hold the subcooling, which is what the refrigerant charge leaves in
the condenser. TMHP has no charge balance; a model with one can hold the
superheat and find the subcooling from the fixed charge (Oak Ridge National
Laboratory, n.d.). Here ``dT_subcool`` is the subcooling wherever the
condenser approach admits it, and less where it does not: the liquid leaves no
colder than the entering water or air plus ``dT_hx_min``. A small condenser
approach therefore reduces the subcooling, not the evaporating temperature.

One ``dT_superheat`` applies at every load. For a unit whose superheat falls
with the load (a thermostatic valve, or a controller that lowers its set
point), give the value at the load that matters most. The one case in which the
model itself lowers the superheat is ``x_suction_min`` below 1, to hold the
discharge temperature (:ref:`suction-cooling-option`).

Suction state and the discharge-temperature limit
=================================================

By default the suction is dry in every family, at the superheat of the
previous section (:func:`tmhp.refrigerant.calc_ref_state`).
The default efficiency maps were fitted to dry-suction data
(:doc:`/validation/compressor-maps`), so the suction stays where they were
measured. Running results report the superheat as ``dT_ref_superheat [K]`` and
the vapour quality at the suction as ``quality_ref_cmp_in [-]`` (1.0 for a dry
suction), the same names in all five families.

By default nothing moves the suction state to hold ``T_dis_max``. A state whose
discharge temperature is above ``T_dis_max`` is outside the envelope, and the
family answers it with a smaller duty or with the unit off (`Answering a point
outside the envelope`_; the inputs are listed in
:doc:`/results/operating-limits`). Every discharge comparison uses the
tolerance ``DISCHARGE_TOL_K`` = 0.01 K.

Real units can hold the discharge temperature by other means as well: a
smaller suction superheat, a two-phase suction, or liquid or vapour injection
where the compressor has a port. The default represents only a lower
compressor speed, as a smaller duty, so a published duty that a unit reaches by
one of the others is delivered short or not at all. The first two can be
switched on with ``x_suction_min`` (next section); injection is not modelled.

.. _suction-cooling-option:

Holding the limit with the suction state
----------------------------------------

``x_suction_min`` is the lowest vapour quality the suction may have. It is 1.0
by default for every refrigerant, which leaves the suction dry; ``None`` and
``"auto"`` read as 1.0. A value below 1 describes a unit that cools its suction
to hold the discharge temperature, as some R32 rotary units do. A state above
``T_dis_max`` is then solved again in two stages:

1. the superheat is lowered, down to 0 K;
2. if that is not enough, the suction becomes two-phase, down to a quality of
   ``x_suction_min``.

The control stops at the driest suction that meets the limit. Where it lowers
the superheat, the smallest evaporator approach (:ref:`fixed-superheat`) falls
with it, to that superheat plus ``dT_hx_min``. A state still
above the limit at ``x_suction_min`` is outside the envelope and is answered as
it is by default. A state below the limit is not touched, so the option changes
only the points the limit binds on. A row the control acted on carries
``discharge_control`` ``True`` with its superheat and quality; the column is
``False`` on every other row, and on every row at the default.

For example, the default 15 kW R32 boiler asked for 15 kW against a 55 °C tank
gives:

.. list-table:: 15 kW R32 boiler, 55 °C tank, 15 kW requested
   :name: suction-cooling-example
   :header-rows: 1
   :widths: 16 42 42

   * - Outdoor
     - Default (dry suction)
     - ``x_suction_min=0.9``
   * - −3 °C
     - 10.1 kW, COP 2.01, superheat 5.0 K
     - 15.0 kW, COP 1.93, quality 0.999
   * - −7 °C
     - off, ``"discharge_temp_above_max"``
     - 15.0 kW, COP 1.82, quality 0.973
   * - −15 °C
     - off, ``"discharge_temp_above_max"``
     - 15.0 kW, COP 1.62, quality 0.915
   * - −20 °C
     - off, ``"discharge_temp_above_max"``
     - 8.6 kW, COP 1.60, quality 0.932

The two COPs at −3 °C are at different duties. At −20 °C the pressure-ratio
ceiling holds the duty in place of the discharge temperature.

What the option does not evaluate:

* **Compressor reliability.** Liquid slugging and the dilution of the oil by
  liquid refrigerant are not modelled. A duty delivered with a wet suction does
  not show that a compressor tolerates that suction.
* **The basis of a quality.** No value of ``x_suction_min`` has an established
  basis. Two-phase suction is an experimentally used way to hold the R32
  discharge temperature (Wang et al., ICEC 2014, paper 1595; Zheng et al., IRACC
  2016, paper 1766; Seong et al., Appl. Sci. 2017), and the published sources
  put the lowest quality for R32 anywhere from 0.60 (the usable level of a
  Daikin patent, US 6,581,397 B1, which rates the reliability highest from 0.75)
  to 0.84--0.91 (where the refrigerant flow of a 3.5 kW R32 unit collapsed).
* **An efficiency penalty.** The efficiency maps are used unchanged, which
  extrapolates them: they were fitted to dry suction and take the pressure
  ratio, the speed and the evaporating temperature, so a wet suction changes the
  efficiency only through the operating point it leads to. Liquid in the suction
  or compression chambers raises the compression power, by an amount that
  depends on the heat exchanged with the liquid and that is partly recovered
  through cooler oil and walls (Dutta, Yanagisawa & Fukuta, Int. J. Refrig. 24
  (2001) 577--587, for a scroll). No relation between suction quality and
  efficiency was found that applies to an unspecified compressor, so the COP of
  a wet-suction row is optimistic.
* **A manufacturer's control.** Neither the order of the stages nor stopping at
  the driest suction has been confirmed against one. The Daikin patent above
  describes a similar order (FIG. 10) without naming the compressor type or the
  test; units also hold a discharge or discharge-superheat target
  with the expansion valve, and compressor makers bound liquid return by the oil
  or shell superheat rather than by the suction quality.
* **The least input of an air conditioner.** Where the control lowers the
  superheat, the evaporating temperature rises until the evaporator admits just
  that superheat, which depends on the condensing temperature. The model takes
  this state at the condenser airflow of least input for one evaporator
  approach; it does not compare the states of all airflows. The unit can run in
  the state it gives, but less condenser airflow, with a higher condensing
  temperature and a lower superheat, can take less input. For air-to-air units
  the input was compared with the least over all pairs of approaches. At the
  default ``T_dis_max`` the two agreed within 0.1 %. With ``T_dis_max`` lowered to
  80--120 °C the input was up to 3 % higher in heating at 30 % of the nameplate
  duty and below, and at most 0.4 % higher elsewhere. With ``T_dis_max`` within
  12 K of the discharge temperature of the smallest duty it was up to 7 % higher
  in heating at the default superheat, and 10 % with ``dT_superheat=8``; in
  cooling the difference stayed below 1 %.

A wet suction is a homogeneous two-phase state at the evaporating pressure
(:func:`tmhp.refrigerant.calc_ref_state`, ``x_suction``): the evaporator outlet
is two-phase, so the evaporator duty is ``m_dot (h_1 - h_4)`` with the wet
``h_1``; the swept mass flow uses the homogeneous density
``1 / (x v_g + (1 - x) v_l)``; the isentropic work is that of the two-phase
state. The cycle balance (condenser = evaporator + refrigerant work) closes
exactly.

The suction state at the limit is not searched with full cycle solves. At
fixed suction and condensing pressure the discharge enthalpy follows from the
suction state and the compressor's ``eta_ov`` and ``f_loss`` alone, so the
suction state whose discharge is ``T_dis_max`` is first computed from the
fluid properties with the efficiencies of the state just solved; the cycle is
then solved there, and the estimate corrected with the efficiencies that solve
returned (it moves with the compressor speed, which a denser, wetter suction
lowers). Two or three cycle solves close the control to 1e-5 K of the limit,
and a point still above the limit at ``x_suction_min`` is recognised with one.
Root finding on full cycle solves is the fallback for a fluid without a
property state or a candidate where a proposed suction state has no cycle.

.. _discharge-limit-against-catalogues:

The limit against the catalogues
--------------------------------

The discharge-temperature limit binds on 17 of the 153 catalogue points of
the scored ASHPB units, all of them R32. 6 points are delivered short of
their published duty with ``capacity_binding`` ``"discharge_temperature"``,
and 11 are off with ``failure_reason`` ``"discharge_temp_above_max"``: the
three Panasonic R32 units at −15 °C outdoors against 55 and 60 °C leaving
water and at −7 °C against 60 °C, the smallest of them (WH-MXC09J3E8) also at
−15 °C against 45 °C, and the Samsung 14 kW unit at −10 °C against 65 °C. None
of these points is scored; the 129 scored points average +1.1 % COP bias
against the catalogues. For example, Panasonic lists 8.7 kW at −15 °C outdoors and 60 °C
leaving water for its nominal 12 kW WH-MXC12J9E8, and the model leaves that
point off. See :doc:`/validation/ashpb-parity` (*Capacity*) for the capacity by
unit.

With ``x_suction_min=0.9``, 16 of the 17 points deliver their published duty at
a COP MAPE of 8.4 % and a bias of +2.8 %: 3 at a smaller superheat and 13 with a
wet suction, at a quality of 0.937 to 0.999. The Samsung point at 65 °C is still
short, held by the condensing temperature. The scored results keep the default.

Answering a point outside the envelope
======================================

How each family answers a point outside the envelope:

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
  which can run at the ceiling, a little above the request.
  With ``x_suction_min`` below 1 the control also acts on a candidate whose
  coils do not carry the cycle, so the coil margins the search reads are those
  of the controlled cycle, here and for ASHPB below.
* **ASHPB outdoor-approach search** — a candidate outside the envelope ranks
  after every solved candidate, including one short of the request at
  ``rps_max``, and before an unphysical state, a coil that cannot carry the
  duty and no cycle; within that tier it is graded by how far outside it is,
  so the search moves to the smaller lift that may be inside. With
  ``x_suction_min`` below 1 a candidate is graded at the control's last stage,
  the suction at ``x_suction_min``.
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
  none the off state carries the request's own reason, or
  ``discharge_temp_above_max`` or ``condensing_temp_above_max`` when the
  smallest duty tried is refused by that limit: no smaller request would run
  either, whatever stopped the larger one.
  A request refused from *below* by the discharge limit is off the same way:
  at a large lift the compressor efficiency falls towards low speed, the
  discharge runs hotter there, past ``T_dis_max``, and such a request has
  no operating point; no larger duty is run in its place
  (:mod:`tmhp.min_capacity`). The search for the smallest duty that runs above
  a refused one (:func:`tmhp.compressor_envelope.raise_duty_within_envelope`: 5 to 200 % of
  the nameplate from the bottom, the boundary bisected to 0.5 %) serves only
  the boilers' tank control, which needs the smallest duty that runs. The
  range that runs can be narrow: the 15 kW R290 boiler at A−20 against a
  60 °C tank runs from about 1.5 kW, where its speed floor sets the least
  duty, to 3.19 kW, where the pressure-ratio ceiling holds it.
  The limits are not monotone in the duty together: above the duties
  that run the pressure ratio or the heat exchanger refuses, below them the
  discharge temperature does (at low speed the efficiency falls). So when no
  rung runs, two neighbouring rungs refused for different reasons are
  bisected by reason, which finds a running range narrower than the ladder
  spacing (R1234yf at A−12 against a 63 °C tank: a 15 kW request runs at
  3.47 kW, below the 25 % rung, held by the pressure ratio). Three short
  cuts keep "no duty runs" cheap: a request refused by the pressure ratio,
  or by a coil short at full airflow, has its 10 % rung solved first, and if
  that is refused the same way nothing in between is tried (those limits
  only tighten with the duty); a rung at which every approach has the
  compressor on its speed floor ends the ladder (smaller requests are the
  same cycles); and a request with no cycle at all is not reduced.
* **Boiler dynamic steps** answer the same way. Each step solves its cycle
  once (at the mean tank temperature of its run, see
  :func:`tmhp.dynamic_context.resolve_step_operation`): as asked if it is
  inside the envelope, otherwise at the duty the same search finds, whose heat then
  sets the run time and the step-average rates (the tank reaches its upper
  bound later); a step for which the search finds no duty that runs is an
  off step with the reason. The start-temperature retry of that function applies the same
  reduction. A step that needs the reduction costs one cycle solve per
  ladder rung and bisection point.


References
==========

Bruderer, H., & Hohl, H. (2008). Effects of electronic expansion valves on
heat pump performance. *9th International IEA Heat Pump Conference*, Zürich,
20-22 May 2008. https://etkhpcorderapi.extweb.sp.se/api/file/908

Oak Ridge National Laboratory. (n.d.). *Notes on Predicting Off-Design
Performance*. DOE/ORNL Heat Pump Design Model.
https://web.ornl.gov/~wlj/hpdm/Predicting_Off_Design.html
