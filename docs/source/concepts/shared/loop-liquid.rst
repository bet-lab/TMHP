.. index:: ! glycol, ! antifreeze, ! brine

.. _source-fluid:

===========
Loop liquid
===========

A liquid carries the heat of the ground or of a body of water to the evaporator. It must not freeze
there, so the models keep it at least 3 K above its freezing point. A machine that comes near this
limit delivers less heat, and then stops. GSHP and GSHPB run on 25 % ethylene glycol by default, which
may cool down to −8 °C, and WSHPB on water, which may cool down to 3 °C. ``source_fluid`` selects
another liquid.

.. chart:: xy-chart
   :data: loop-liquid-limit
   :name: loop-liquid-limit-chart
   :alt: Largest duty of the default 8 kW GSHPB with a 50 °C tank against the temperature of the liquid from the ground, for three liquids. At the default loop flow, 25 % ethylene glycol gives 8 kW from −5.5 °C and runs from −7.6 °C, 30 % propylene glycol from −7.4 and −9.4 °C, and water from 5.8 and 3.6 °C. In warmer liquid all three reach the ceiling of the compressor, 9.7 kW at −16 °C and 16.7 kW at 12 °C.

   The largest duty of the default 8 kW GSHPB with a 50 °C tank, against the temperature of the
   liquid that arrives from the ground (``T_source``). Each liquid has its curve; at temperatures
   below its open circle the machine does not run. "Compressor alone" is the same machine with a
   liquid that never freezes.

Between the open circle and the grey line the liquid sets the largest duty, not the compressor. The
curves are steep because the liquid cools in proportion to the heat taken from it, by about 3 K at
the nameplate duty. With the default liquid the machine delivers its 8 kW down to −5.5 °C and stops
at −7.6 °C.

A larger loop flow cools less. At twice the default flow the machine delivers its 8 kW down to
−6.7 °C. The larger flow also needs more pump power. The default ``E_pmp`` follows the capacity and
not the flow, so give both. A WSHPB with the same liquid and tank has the same curves within 3 %.

The liquids
===========

.. chart:: range-chart
   :data: loop-liquids
   :name: loop-liquids-chart
   :alt: The temperatures at which nine loop liquids may leave the evaporator. The lower limits are −12.4 °C for 25 % ethanol, −11.6 °C for 30 % ethylene glycol, −9.8 °C for 30 % propylene glycol, −8.0 °C for 25 % ethylene glycol and 3.0 °C for water. Each lies 3 K above the freezing point.

   The coldest temperature at which each liquid may leave the evaporator, 3 K above its freezing
   point. The value on the right is the viscosity at 0 °C.

``source_fluid`` takes ``"water"`` or a mixture named by its base and its concentration by mass:
``"MEG-25%"`` for ethylene glycol, ``"MPG-25%"`` for propylene glycol, ``"ethanol-20%"`` for ethanol.
Every concentration from 5 to 60 % is accepted.

A lower limit costs viscosity. At 0 °C the mixtures are two to four times as viscous as water, and a
viscous liquid turns laminar in the U-tube at a higher flow. The borehole resistance then rises by
half, and the constructor warns. In the default 26 mm pipe at the default flow, 25 % ethylene glycol
stays turbulent down to about 2.6 kW of nameplate for each borehole, and propylene glycol of the same
strength down to about 4 kW. Below that, give a larger ``ground_flow_ref_lpm`` or a smaller pipe.

What a row says at the limit
============================

In heating the coldest liquid is the one that leaves the evaporator (``T_bhe_f_in [°C]``), and the
limit is held there.

.. list-table::
    :class: stack-narrow
    :header-rows: 1
    :widths: 34 26 40

    * - At the requested duty the liquid
      - The machine
      - The row
    * - stays above its limit
      - delivers the request
      - ``capacity_binding`` does not name the liquid
    * - would leave below its limit
      - delivers the largest duty that keeps the limit
      - ``capacity_clamped = "max"``, ``capacity_binding = "source_fluid_freezing"``, and that duty in
        ``Q_max [W]``
    * - leaves or arrives below its limit at every duty the compressor can give
      - does not run
      - ``failure_reason = "source_fluid_freezing"``, no heat, no power, NaN COP

The last two rows come with an :class:`tmhp.OperatingLimitWarning` that names the limit and the
temperature the request would have needed.

The comments of this example give the duty and the temperature of the liquid that leaves the evaporator:

.. code-block:: python

   import tmhp

   gshpb = tmhp.GroundSourceHeatPumpBoiler()  # 25 % ethylene glycol
   gshpb.analyze_steady(T_tank_w=50, T_source=0, Q_ref_tank=8000)     # 8.0 kW at −2.6 °C
   gshpb.analyze_steady(T_tank_w=50, T_source=-6, Q_ref_tank=8000)    # 6.4 kW at −8.0 °C
   gshpb.analyze_steady(T_tank_w=50, T_source=-10, Q_ref_tank=8000)   # off

   water = tmhp.GroundSourceHeatPumpBoiler(source_fluid="water")
   water.analyze_steady(T_tank_w=50, T_source=10, Q_ref_tank=8000)    # 8.0 kW at 7.1 °C
   water.analyze_steady(T_tank_w=50, T_source=5, Q_ref_tank=8000)     # 5.8 kW at 3.0 °C
   water.analyze_steady(T_tank_w=50, T_source=0, Q_ref_tank=8000)     # off

In ``analyze_dynamic`` the limit is held on the liquid while the compressor runs
(``T_bhe_f_in_running [°C]``), to about 0.01 K, the tolerance of the search for the duty. A
compressor held to a smaller duty runs longer, and the ground answers to that longer run, so a GSHPB
step repeats its cycle until the ground and the tank temperature it was solved for are those its run
gives. Where the ground carries no run of the step within the limit, the compressor stays off. Every step
carries the same keys, and one warning at the end of the run counts the reduced and the refused steps
(:ref:`operating-limit-warning`).

.. important::

   ``ground_flow_control="optimal_power"`` does not know the limit. Near it, the flow of least power
   can be a low flow that cools the liquid too far, so that the duty is reduced or refused where a
   larger flow would have run. For a loop near its limit, set the flow yourself: keep the constant
   control, or pass ``ground_flow_lpm``.

.. dropdown:: Which limit acts first

   ``analyze_steady`` applies the limits in this order:

   1. The compressor's own limits, among them the condensing limit, reduce the duty.
   2. A request below what the compressor delivers at its lowest speed is not run
      (``"compressor_min_speed"``), whatever the temperature of the liquid.
   3. The limit of the liquid is held at the operating point that is left. A variable-speed machine
      lowers its speed until the liquid keeps the limit. At the lowest speed there is no smaller duty,
      and the machine is off.

.. dropdown:: Why 3 K

   The evaporator surface is colder than the liquid that leaves it. With the default source heat
   exchanger and flow the refrigerant evaporates 3.2 K below the leaving liquid at the B0/W55 rating
   (3.7 K at B0/W35), so the margin keeps the surface at about the freezing point.

   Only the leaving liquid is checked. Where the approach is larger, the refrigerant can be colder than
   the freezing point: with a 35 °C tank, a −5.1 °C source and 8 kW, the default liquid leaves at
   −7.9 °C, 3.1 K above its freezing point of −11.0 °C, and the refrigerant evaporates at −11.3 °C.

   Installation rules of manufacturers ask for a freezing point 10–15 °F below the lowest *entering*
   temperature of the loop, which is 2.6–5.3 K below the leaving liquid at a loop difference of 3 K,
   and for antifreeze whenever the loop may enter below 40–45 °F. The 3 K lie inside this range.

What the liquid changes, and what it does not
=============================================

For a given source temperature and the default flow, the liquid changes the limit and nothing else:
the default flow is set so that every liquid cools by the same 3 K, and heat and COP are the same for
glycol and for water. In a run with a borefield the liquid also changes the borehole resistance,
through the film inside the U-tube. This is little as long as the flow is turbulent: 0.163 m·K/W for
the default GSHPB, against 0.161 with water.

Some parts of the model do not follow the liquid. With glycol, the hydraulic pump model
(``hydraulic_pump``, ``pump_map``, ``ground_flow_control="optimal_power"``) gives too little pump
power. For the options that compute the loop as water, ``source_fluid="water"`` is the consistent
choice where the liquid from the ground stays above 6 °C.

.. dropdown:: The six parts that do not follow the liquid

   ``UA_ground``
      The conductance, ``hp_capacity / LMTD_ground_rated``, is not reduced for the poorer film
      coefficient of a mixture: the default LMTD of 6.5 K does not name a liquid. Give a larger
      ``LMTD_ground_rated`` (a smaller conductance) when you know it.

   Default pump power
      It is the ASHRAE grade B allowance for the capacity, whatever the liquid. A grade describes the
      whole installation, pipe sizes included, so a glycol loop designed to grade B has it too.

   Loop hydraulics and the coupled flow solver
      The pipe loss of the hydraulic pump model, the flow-dependent borehole resistance
      (``variable_Rb``) and the liquid temperature in the coupled ground-flow solver are computed with
      the properties of water (:mod:`tmhp.ground_loop`, :mod:`tmhp.ground_flow_control`).

      - The pipe loss is computed at 1.0 instead of 3.7 mPa·s, which understates the pump power.
      - The heat capacity flow of the coupled solver is 7 % too large. The borehole wall it reports is
        then too low by 3.4 % of the loop temperature difference. A wall given as 16 °C comes back as
        15.95 °C from the four boreholes of the example in :doc:`/concepts/shared/ground-flow`, and as
        15.80 °C from the default GSHPB, which puts 8 kW on one borehole
        (``ground_flow_control="optimal_power"``, 45 °C tank).

      A model whose ``source_fluid`` you chose says so in a ``UserWarning``. A model left on its default
      liquid does not.

   Attached borefields
      :meth:`tmhp.borefield.FieldGroundResponse.attach` computes the borehole resistance of its field
      for water.

   Dynamic borehole response
      ``borehole_dynamics``, on by default, takes the heat capacity and density of water
      (:func:`tmhp.borehole_capacity.enable_borehole_dynamics`). At the start of a run it cancels the
      loop temperature difference with a heat capacity flow 7 % larger than that of the default glycol.
      The liquid that enters the heat pump then starts 0.11 K above the ground instead of at it (8 kW
      machine, rated duty).

   Solar collector on the ground loop
      :class:`~tmhp.GSHPB_STC_ground`, and :class:`~tmhp.GSHPB_STC_routed` while it charges the ground,
      send the liquid of the ground loop through the collector, and the collector computes it as water.
      The default glycol would leave it warmer. At noon, with 600 W/m² of direct and 150 W/m² of diffuse
      radiation on 10 m² and 12 L/min entering at 15 °C, it would rise by 7.31 K, and the model reports
      6.82 K. The heat collected differs by 0.2 %.

.. dropdown:: Where the properties come from

   The freezing point and the properties of a mixture are those of CoolProp's incompressible mixtures
   (``INCOMP::MEG``, ``MPG``, ``MEA``), which are the fits of Å. Melinder, *Properties of Secondary
   Working Fluids for Indirect Systems*, IIR, 2010. They are read at 0 °C, the liquid inlet of the
   brine rating points, and stay constant during a run. Water has 1000 kg/m³, 4186 J/(kg·K), 1.0 mPa·s
   and 0.606 W/(m·K).

   The Reynolds number in the U-tube takes the viscosity at the inlet temperature of the heating rating
   (``mu_bhe_f_design``): 0 °C for GSHP and GSHPB, 10 °C for WSHPB. For water this is 1.79 and
   1.31 mPa·s (:meth:`tmhp.source_fluid.SourceFluid.viscosity`).

   25 % ethylene glycol is the default of the ground-source models because ground loops are rated and
   run with brine (EN 14511 B0; ISO 13256-1 with the liquid entering at 0 °C), and because of the
   common mixtures it stays turbulent in the default U-tube at the default flow.

.. dropdown:: A liquid of your own, or no limit

   A :class:`tmhp.source_fluid.SourceFluid` describes any other liquid. ``T_min_C`` sets a limit other
   than 3 K above the freezing point. A freezing point far below the loop leaves the limit out, for
   example to see what the machine would deliver without it:

   .. code-block:: python

      from tmhp import GroundSourceHeatPumpBoiler
      from tmhp.source_fluid import SourceFluid

      brine = SourceFluid("site brine", T_freeze_C=-15.0, rho=1040.0, cp=3700.0, mu=0.006, k=0.43, T_min_C=-10.0)
      gshpb = GroundSourceHeatPumpBoiler(source_fluid=brine)

      no_limit = SourceFluid("water without a limit", T_freeze_C=-60.0, rho=1000.0, cp=4186.0, mu=0.001, k=0.606)
      gshpb = GroundSourceHeatPumpBoiler(source_fluid=no_limit)
