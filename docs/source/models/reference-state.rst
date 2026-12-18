==========================
Compressor reference state
==========================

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
speed and reference refrigerant mass flow are then solved self-consistently at
the model's standard/reference rating condition.

What each symbol means
======================

.. list-table::
    :header-rows: 1
    :widths: 22 78

    * - Symbol
      - Meaning (identical in every model)
    * - ``hp_capacity``
      - Rated/reference capacity: load-side duty at the rating condition.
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
:doc:`/concepts/failure-reason-semantics` for the operating conditions.

Secondary flows are each model's own reference flows (``dV_*_fan_a_ref``,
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
