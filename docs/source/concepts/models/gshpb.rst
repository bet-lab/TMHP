.. rst-class:: model-theory

============
GSHPB theory
============

.. |gshpb| raw:: html

   <span class="glossary" data-term="gshpb">GSHPB</span>

For a working example and the main inputs, see the :doc:`GSHPB guide </models/gshpb>`.

Overview
========

|gshpb| solves the closed refrigerant cycle against a borehole heat
exchanger characterised by a precomputed **g-function**. The class is
:class:`tmhp.GroundSourceHeatPumpBoiler`. Composed variants
extend it the same way ASHPB's do:

- :class:`tmhp.GSHPB_STC_preheat`
- :class:`tmhp.GSHPB_STC_tank`
- :class:`tmhp.GSHPB_STC_ground`
- :class:`tmhp.GSHPB_STC_routed`
- :class:`tmhp.GSHPB_PV_ESS`

The base class and all variants report ``E_tot [W]`` as the whole electric
draw: compressor ``E_cmp`` + source-loop pump ``E_pmp`` + the collector-loop
pump ``E_stc_pump`` (tank, ground, routed; the mains-driven preheat has none)
+ the UV lamp ``E_uv`` (the base class and ``GSHPB_PV_ESS`` with ``uv=``; the
STC variants do not simulate a ``uv=`` lamp and refuse one). The
lamp is counted once: ``GSHPB_PV_ESS`` routes the base class's ``E_tot``.
A model run twice with the same inputs gives the same result.

The collector, its irradiance inputs (direct-normal ``I_DN`` and
diffuse-horizontal ``I_dH``, transposed to the collector plane with the sun
position from ``latitude``/``longitude``/``utc_offset_h``/``start_time``), the
loop controller with its storage high limit and the preheat circuit are the
same as for the ASHPB variants — see :doc:`/concepts/shared/subsystems`,
"Solar inputs and the collector model". The STC scenario logic is shared by both families
(``tmhp._stc_scenarios``).

.. _gshpb-defaults:

Default sizing
==============

``hp_capacity`` (default 8 kW) and the refrigerant set the component
sizes. The constructor uses :doc:`B0/W55 </concepts/shared/compressor>` to solve
the rated compressor speed. At the default flow the plate condenser
takes in water at 50 °C and delivers it at 55 °C.

For a lower-temperature example, the B0/W35 row of ``operating_range()``
uses 30 °C entering water and 35 °C leaving water. With the default R290
machine the condensing temperature is 2.0 K above the water outlet, the
evaporating temperature is −6.7 °C and the cycle COP is 4.04. The loop
liquid leaves the heat pump at about −3 °C. This point requires an
antifreeze such as the default 25 % ethylene glycol (see :ref:`source-fluid`).

.. list-table::
    :header-rows: 1
    :widths: 26 34 40

    * - Argument
      - Default
      - Rule
    * - ``m_dot_w_rated``
      - ``hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated`` 5 K
      - Circulation flow through the plate condenser (the EN 14511 30/35 °C
        rating). ``0`` selects a coil without circulating water, whose
        ``LMTD_tank_hx_rated`` you give.
    * - ``LMTD_tank_hx_rated``
      - 4.0 K
      - Rating-point LMTD of the plate condenser at the rated circulation
        flow, the tank water entering it. Its conductance is
        ``UA_tank_hx = hp_capacity / LMTD_tank_hx_rated`` (2,000 W/K at 8 kW).
    * - ``LMTD_ground_rated``
      - 6.5 K
      - Rating-point LMTD of the fluid-to-refrigerant evaporator at the rated
        loop flow. Its conductance is
        ``UA_ground = hp_capacity / LMTD_ground_rated`` (1,231 W/K at 8 kW)
        (:doc:`/validation/defaults`, *Heat-exchanger conductance*).
    * - ``ground_flow_ref_lpm``
      - ``0.75 × hp_capacity / (ρ c · 3 K)``
      - Rated source-side heat at a 3 K loop temperature difference:
        ``ρ c`` is that of ``source_fluid``: 3.84 L/min per kW of the default
        25 % ethylene glycol (30.8 L/min at 8 kW), 3.58 of water, shared evenly
        by the boreholes.
    * - ``E_pmp``
      - ``75 W/ton × hp_capacity``
      - Upper bound of ASHRAE ground-loop pumping grade B, 21.3 W per kW
        (171 W at 8 kW). Used when the hydraulic pump model
        (``hydraulic_pump``) is off; it enters ``cop_sys`` in full and warms
        the fluid entering the evaporator.
    * - ``N_1``, ``N_2``, ``H_b``
      - 200 m boreholes on a near-square grid
      - With none of the three given, boreholes are added until the rated
        source-side heat (``0.75 × hp_capacity``) is at most 50 W per metre:
        one borehole up to 13.3 kW, 2 at 14 kW, 2 × 2 at 30 kW, 3 × 3 at
        100 kW.

A value you pass is used as given; the older names some of these arguments
had are listed under :ref:`Deprecated arguments <api-gshpb-deprecated-arguments>`.
The constructor warns (``UserWarning``) when

- a field you describe carries more than 80 W/m at the rated point;
- the default flow is laminar in the U-tubes (``Re < 2300``, e.g. many
  boreholes on a small machine, or a viscous antifreeze mixture);
- ``T_tank_w_upper_bound`` plus the tank heat-exchanger approach
  (``hp_capacity / K_tank_hx``, with ``K_tank_hx`` the heat the exchanger
  carries per kelvin of condensing temperature above the tank water) is at or
  above the refrigerant's critical
  temperature: no cycle exists there, so the tank could not reach the set
  point.

The compressor envelope also ends at a condensing pressure (``T_cond_max``,
by refrigerant: R410A, R32, R407C 65 °C; R290 75 °C; R134a 80 °C; see
:doc:`/results/operating-limits`). The cycle condenses at the
tank temperature plus the tank heat-exchanger approach, so the highest tank
temperature the machine heats at its nameplate duty, the *cut-out*, is
``T_cond_max`` less ``hp_capacity / K_tank_hx``. ``condensing_limit_control``
says what a dynamic run does there:

- ``"reduce_duty"``, the default with the lumped tank, is an inverter unit. It
  charges on past the cut-out at the duty the limit leaves,
  ``K_tank_hx (T_reach − T)``, down to the smallest continuous duty. A
  ``T_tank_w_upper_bound`` above the tank temperature at which that duty meets
  the limit is capped there, evaluated with the fluid from the ground at
  ``Ts``, or at the cut-out where another limit withholds the reduced duty
  with that fluid; each step applies the stop of the ground as it finds it.
- ``"stop"`` is a fixed-speed unit, or a controller that ends the charge on its
  high-pressure protection: the charge ends at the cut-out and the set point is
  capped there. The multi-node tanks always stop. Their coil has its own
  cut-out, at which the compressor already holds its water (below), and the
  constructor refuses ``"reduce_duty"`` with them.

A capped set point comes with an ``OperatingLimitWarning``, and
``T_tank_w_setpoints_requested`` keeps the values asked for.

With ``"reduce_duty"`` the tank's approach
to the limit is solved inside the step: one hour from 50 °C with set points
70–72 °C ends within 0.03 K, 0.01 % of heat and 0.6 % of electricity with
60 s, 600 s and 3600 s steps (see
:ref:`Charging at the condensing limit <reduced-duty-charging>` for where that
stops holding: a tank that loses much heat, and the R32 unit on undisturbed
ground at 1 to 3.5 °C; rows carry
``reduced_duty_fraction [-]``). It applies where the condensing limit governs
the stretch from the cut-out to that stop, which every step that gets there
checks with three cycles against the ground as it finds it (the default unit
qualifies with undisturbed ground from 3 to 20 °C, the range tried). The
three cycles sample the stretch; a step also checks its own cycle at the mean
of its own stretch, so a limit that acts only between the three sampled tank
temperatures withholds some steps and not others, and the charge then depends
on the step size (:ref:`Charging at the condensing limit <reduced-duty-charging>` has a measured case). Where
another limit does -- the ground loop's freezing limit with a cold field -- reduced-duty
charging is withheld: the step is solved exactly as ``"stop"`` solves it, and
``reduced_duty_withheld`` names the limit (``"source_fluid_freezing"``).

``analyze_steady`` against a hotter tank returns the duty that condenses on
the limit (``capacity_clamped == "max"``, ``capacity_binding ==
"condensing_temperature"``), or the off state with
``failure_reason == "condensing_temp_above_max"`` when no duty fits. A 65 °C
set point is inside the envelope of R290 and R134a. For the other refrigerants
the default machine is capped at 62.8 °C for R410A, 62.7 °C for R32 and
58.8 °C for R407C; the lower set point stays at 55 °C. At its nameplate duty
it reaches ``T_cond_max`` less the approach ``hp_capacity / K_tank_hx`` (7.0 K
for the default machine): 57.9 °C, 58.0 °C and 54.2 °C, where ``"stop"`` caps
the set points. This is why
the default refrigerant is R290: the default machine charges its tank to the
default 65 °C set point condensing at 72.0 °C at the nameplate duty, 3.0 K
inside the 75 °C limit. With ``ref="R410A"`` give ``T_tank_w_upper_bound=62``
or lower; the default 65 is cut back to 62.8 °C.

Cycle closures
==============

Two relations hold in every running result (``analyze_steady`` and each
``analyze_dynamic`` row).

- **Suction superheat.** It is ``dT_superheat`` at every operating point, so
  the evaporating temperature is at least ``dT_superheat + dT_hx_min`` below
  the entering ground fluid (:ref:`fixed-superheat`). With ``x_suction_min``
  below 1 the discharge limit can lower it (:ref:`suction-cooling-option`).
- **Tank heat exchanger on a speed bound.** When the request is below what the
  compressor delivers at ``rps_min`` (``capacity_clamped == "min"``) or above
  its ``rps_max`` duty (``"max"``), the condensing temperature is solved from
  the heat actually delivered, ``Q_ref_tank = K_tank_hx × dT_ref_tank``, not
  from the request. ``dT_ref_tank [K]`` is the approach the cycle ran at and
  ``tank_hx_residual [W]`` the remaining imbalance (zero unless the closure
  could not be bracketed, as on the pressure-ratio floor). On the speed floor
  the running machine does not depend on the request.

The evaporator approach is solved between that smallest value, 5.5 K by
default, and 20 K. Where the heat exchanger could carry more than the duty at
the smallest one (a compressor at low speed against an evaporator sized for
the full capacity), the cycle runs there, with area to spare.

.. _source-fluid:

Ground-loop liquid and its freezing limit
=========================================

``source_fluid`` says what circulates between the borefield and the
evaporator (:mod:`tmhp.source_fluid`). The same argument and the same rule
apply to :class:`tmhp.GroundSourceHeatPump` and
:class:`tmhp.WaterSourceHeatPumpBoiler`. Without ``source_fluid``, the GSHPB
and the GSHP run on **25 % ethylene glycol** (``"MEG-25%"``) and the WSHPB on
**water**. A ground loop is rated and operated with brine (EN 14511 B0,
ISO 13256-1 with the liquid entering at 0 °C), and of the common fills this
one stays turbulent in the default U-tube at the default flow.

.. list-table::
    :header-rows: 1
    :widths: 22 16 18 14 16 14

    * - ``source_fluid``
      - Freezing point
      - Operating limit
      - ``ρ c`` vs water
      - Viscosity
      - Conductivity
    * - ``"MEG-25%"`` (default of GSHP and GSHPB)
      - -11.0 °C
      - -8.0 °C
      - 0.93
      - 3.7 mPa s
      - 0.465 W/(m K)
    * - ``"water"`` (default of WSHPB)
      - 0.0 °C
      - 3.0 °C
      - 1.00
      - 1.0 mPa s
      - 0.606 W/(m K)
    * - ``"MPG-20%"``
      - -7.2 °C
      - -4.2 °C
      - 0.96
      - 4.3 mPa s
      - 0.471 W/(m K)
    * - ``"MPG-25%"``
      - -9.8 °C
      - -6.8 °C
      - 0.95
      - 5.5 mPa s
      - 0.450 W/(m K)
    * - ``"MPG-30%"``
      - -12.8 °C
      - -9.8 °C
      - 0.94
      - 7.1 mPa s
      - 0.428 W/(m K)
    * - ``"MEG-30%"``
      - -14.6 °C
      - -11.6 °C
      - 0.91
      - 4.3 mPa s
      - 0.446 W/(m K)
    * - ``"ethanol-20%"``
      - -11.1 °C
      - -8.1 °C
      - 1.02
      - 5.2 mPa s
      - 0.448 W/(m K)

``MPG`` is propylene glycol, ``MEG`` ethylene glycol; the number is the
concentration by mass, anything from 5 to 60 % (``"MPG-33%"``). Freezing point
and properties of a mixture are read from CoolProp's incompressible mixtures
(``INCOMP::MEG``, ``MPG``, ``MEA``: the fits of Å. Melinder, *Properties of
Secondary Working Fluids for Indirect Systems*, IIR, 2010) at 0 °C, the liquid
inlet of the brine rating points, and are constants during a run; water keeps
the constants the models have always used (1000 kg/m³, 4186 J/(kg K),
1.0 mPa s, 0.606 W/(m K)). The Reynolds number of the source side (the
laminar-flow warning and the film inside the U-tube in ``R_b``) takes the
viscosity at the heating rating inlet instead, 0 °C for GSHP and GSHPB and
10 °C for WSHPB: the table's value for a mixture, and for water 1.79 mPa s
(ground loop) or 1.31 mPa s (WSHPB) rather than 1.0
(:meth:`tmhp.source_fluid.SourceFluid.viscosity`, attribute
``mu_bhe_f_design``).
A :class:`tmhp.source_fluid.SourceFluid` built by hand stands for any other
liquid or any other limit.

**The limit.** The loop liquid is never colder than its freezing point plus
3 K. In heating the coldest liquid is the one leaving the evaporator
(``T_bhe_f_in [°C]``). The 3 K is the distance between that liquid and the
evaporator surface: with the default source heat exchanger and flow the
refrigerant evaporates 3.2 K below the leaving liquid at the B0/W55 rating
(3.7 K at B0/W35). The limit is checked on the leaving liquid only: where the
evaporator approach is larger the evaporating refrigerant can sit below the
freezing point (at ``T_tank_w=35``, ``T_source=-5.1`` and 8 kW the liquid leaves
at -7.9 °C, 3.0 K above the freezing point of -10.97 °C, and the refrigerant
evaporates at -11.3 °C). The limit is also inside the range of manufacturers' installation
rules, which ask for a freezing point 10-15 °F below the lowest *entering*
loop temperature (2.6-5.3 K below the leaving liquid at a 3 K loop
difference) and for antifreeze whenever the loop may enter below 40-45 °F.

**At the limit** a variable-speed unit lowers its compressor speed, and so does
the model (``analyze_steady`` applies the limits in this order: the compressor
envelope with its condensing limit reduces the duty first; a request the
compressor at its minimum speed delivers more than at every operating point is
answered with the unit off, ``"compressor_min_speed"``, before any liquid
temperature is looked at -- as in :doc:`gshp` -- and the loop liquid's limit
is then held on the operating point the request has; a compressor already on
its speed floor has no smaller state, so there the limit switches it off). A duty that would chill the liquid below the limit is reduced to the
largest one that does not: the result runs with ``capacity_clamped == "max"``
and ``capacity_binding == "source_fluid_freezing"``, ``Q_max [W]`` being what it
delivers. When no duty helps -- the liquid already arrives below the limit, or
it leaves below it even at the compressor's lowest speed -- the compressor does
not run: the off state with ``failure_reason == "source_fluid_freezing"`` (heat
and power 0, COP NaN) and a ``tmhp.OperatingLimitWarning`` that names the
liquid's limit and the temperature it would have run at. In ``analyze_dynamic``
the limit is applied to the liquid while the compressor runs
(``T_bhe_f_in_running [°C]``); reduced steps carry ``capacity_binding``, off
steps the ``failure_reason``, and the warning at the end of the run counts both
(:ref:`operating-limit-warning`).

.. code-block:: python

   from tmhp import GroundSourceHeatPumpBoiler

   gshpb = GroundSourceHeatPumpBoiler()                        # 8 kW, 25 % ethylene glycol
   gshpb.analyze_steady(T_tank_w=35, T_source=0, Q_ref_tank=8000)    # 8.0 kW, leaves at -2.9 °C
   gshpb.analyze_steady(T_tank_w=35, T_source=-6, Q_ref_tank=8000)   # 5.6 kW, leaves at -8.0 °C
   gshpb.analyze_steady(T_tank_w=35, T_source=-10, Q_ref_tank=8000)  # off: source_fluid_freezing

   water = GroundSourceHeatPumpBoiler(source_fluid="water")
   water.analyze_steady(T_tank_w=45, T_source=10, Q_ref_tank=8000)   # 8.0 kW, leaves at 7.0 °C
   water.analyze_steady(T_tank_w=45, T_source=5, Q_ref_tank=8000)    # 5.5 kW, leaves at 3.0 °C
   water.analyze_steady(T_tank_w=45, T_source=0, Q_ref_tank=8000)    # off: source_fluid_freezing

**What the loop liquid changes.** Its ``ρ c`` enters the loop temperature
difference, the evaporator effectiveness and the default flow (which keeps the
3 K); its viscosity and conductivity enter the borehole resistance ``R_b`` (the
film inside the U-tube) and the laminar-flow warning. Five things do not
follow it:

- ``UA_ground``, ``hp_capacity / LMTD_ground_rated``, is not derated for the
  mixture's poorer film coefficient: the default LMTD of 6.5 K does not name
  a liquid. Give a larger ``LMTD_ground_rated`` (a smaller conductance) when
  you know it.
- The default pump power is the ASHRAE grade B allowance for the capacity,
  whatever the liquid. A grade is a property of the whole installation, pipe
  sizes included, so a glycol loop designed to grade B has it too.
- The pipe loss of the hydraulic pump model (``hydraulic_pump``, ``pump_map``,
  ``ground_flow_control="optimal_power"``), the flow-dependent borehole
  resistance (``variable_Rb``) and the fluid-temperature closure of the
  coupled ground-flow solver are evaluated with the properties of water
  (:mod:`tmhp.ground_loop`, :mod:`tmhp.ground_flow_control`), also for the
  default glycol. The pump power of the hydraulic model is then understated
  (the pipe loss is computed at 1.0 instead of 3.7 mPa s), and the loop
  temperature of the coupled solver is closed with a heat-capacity flow 7 %
  too large: a 16 °C borehole wall is reported as 15.97 °C. For these options
  ``source_fluid="water"`` is the consistent choice above 6 °C. A model whose
  ``source_fluid`` you chose says so in a ``UserWarning``; one left on its
  default does not.
- :meth:`tmhp.borefield.FieldGroundResponse.attach` evaluates the borehole
  resistance of its field for water.

- The dynamic borehole response (``borehole_dynamics``, on by default) is built
  with the heat capacity and density of water
  (:func:`tmhp.borehole_capacity.enable_borehole_dynamics`). It cancels the
  loop temperature difference ``Q / (2 ṁ c)`` at the start of a run with
  water's ``ṁ c``, 7 % larger than that of the default flow of the default
  glycol: the liquid entering the heat pump then starts 0.11 K above the
  ground instead of at it (8 kW machine, rated duty).

The flow optimiser of ``ground_flow_control="optimal_power"`` does not know
the limit either: it picks the flow of least total power, which near the limit
can be a low flow with a large loop temperature difference. The duty is then
reduced, or the point refused, where a larger flow would have run. Prescribe
the flow (constant control, ``ground_flow_lpm``) for a loop that runs near its
limit.

At 0 °C a glycol mixture is four to seven times as viscous as water. In the
default 26 mm U-tube the default 3 K flow of the default 25 % ethylene glycol
is turbulent down to about 2.6 kW per borehole (``Re`` 2300 at 10 L/min;
3520 for a 4 kW borehole, 7040 for 8 kW). Below that, and for propylene
glycol of the same strength below about 4 kW per borehole, the flow is
laminar, the borehole resistance rises by half and the constructor warns:
give a larger ``ground_flow_ref_lpm`` or a smaller pipe.

.. note::

   The GSHPB and the GSHP default to 25 % ethylene glycol, which runs down
   to -8.0 °C, and a loop declared as water stops at 3 °C. The glycol's
   properties enter the results: the system COP of the default 4 kW
   ``GroundSourceHeatPump`` against a 0 °C borehole wall is 3.558, and that of
   this boiler (R290) is 3.718 at B0/W35 and 2.575 at B0/W55
   (``operating_range()``). To run with the properties of water and no limit
   to speak of, pass a hand-built fluid:

   .. code-block:: python

      from tmhp import GroundSourceHeatPumpBoiler
      from tmhp.source_fluid import SourceFluid

      legacy = SourceFluid("water without a freezing point", -60.0, rho=1000.0, cp=4186.0, mu=0.001, k=0.606)
      gshpb = GroundSourceHeatPumpBoiler(source_fluid=legacy)

.. _boiler-steady-min-capacity:

Steady state: a request without an operating point
==================================================

A request without an operating point is not run, as in :doc:`ashp` and
:doc:`gshp` (:mod:`tmhp.min_capacity`). With the source flow and the tank
temperature given, the operating point of a request is the one approach at
which the source heat exchanger carries it; where the compressor needs less
than ``rps_min`` there, it delivers more than the request, and
``analyze_steady`` returns the off row of the point — no heat, no power (the
loop pump is off with the compressor), NaN COP — with ``failure_reason ==
"compressor_min_speed"``, ``capacity_clamped == "min"``, ``Q_request [W]`` the
request against a ``Q_ref_tank [W]`` of zero, and the heat of that
minimum-speed point in ``Q_min [W]``, a diagnostic (NaN on every other row).

The default machine (8 kW, R290) at a 0 °C source and a 35 °C tank delivers
1.90 kW at its minimum speed: a 400 W or a 1 kW request is not run.

A dynamic run uses the tank thermostat: it switches the compressor, which
runs at ``hp_capacity`` — not at its minimum speed — for ``runtime_fraction
[-]`` of a step, and the row is the step mean (next section). No standby power
is added to the off time.

Dynamic operation
=================

``analyze_dynamic`` follows the tank thermostat (``T_tank_w_lower_bound``
/ ``T_tank_w_upper_bound``, 55 / 65 °C) inside each step: a step reports
the fraction of it the compressor ran (``runtime_fraction [-]``), its
starts (``hp_starts [-]``), and heat, power and ground heat averaged
over the step. ``min_on_time_s`` / ``min_off_time_s`` (default 0) hold
the compressor to a minimum run and rest time. See
:ref:`time-step-and-thermostat`.

On a step the compressor runs only part of, loads are kept by source: the
compressor extracts only while it runs, a solar collector charging the
ground (``GSHPB_STC_ground``, ``GSHPB_STC_routed``) injects for the whole
step. The ground history and the borehole wall take the step-average net
load (the ground's step-mean response). The reported fluid temperatures
``T_bhe_f*`` are step-time averages -- the borehole resistance and loop
temperature difference are linear in the load, so continuous in the run
fraction and equal to the injection-only state when the compressor does
not run. ``T_bhe_f*_running`` are the fluid while the compressor runs (its
running extraction net of the injection), which the evaporator's
source-side exergy uses. With the dynamic borehole (the default) they are
the mean over the run itself, from the borehole's response to the running
load over that part of the step, so they do not jump when the thermostat
switches inside a step (:doc:`/concepts/shared/ground-response`); ``T_bhe`` is the physical
borehole wall.

The cycle of a step is solved against that running fluid of the *same*
step: the borehole's response to the step's own load, the borehole
resistance and the loop temperature difference are closed together with
the cycle (to 10\ :sup:`-4` K), so in every running row
``T_ref_evap_sat < T_bhe_f_out_running`` (and, with the steady borehole,
``T_bhe_f_out_running <= T_bhe_f_out``). A ground coupler
without ``preview_wall_temperature_rise`` cannot evaluate an uncommitted
load; with such a backend the cycle reads the previous step's outlet.

The constructor's ``dt_s`` (default 3600 s) is not the simulation step:
no result depends on it. The g-function is tabulated from a lag time of
one hour whatever ``dt_s`` is (shorter lags are interpolated linearly from
zero). Pass the simulation step to ``analyze_dynamic``. Hourly steps keep the tank
within its bounds, but they average hot-water draws over the hour; use
10–15 min steps or shorter when the draw profile matters.


Source-side mechanics
=====================

For the GSHPB and the GSHP, the source-side dynamics are encoded in a
**g-function** — the dimensionless thermal response of a borehole
field to a unit heat-extraction step. TMHP precomputes the
g-function once via
`pygfunction <https://github.com/MassimoCimmino/pygfunction>`_ and
interpolates it during the simulation, so the per-step cost stays
constant whether the field is one borehole or a hundred.

The precomputed grid covers ``1.5 × t_max_s`` (default one year). A longer
simulation does not extrapolate it: the g-function is recomputed by
pygfunction to cover the requested time (about 0.2 s for a 10 × 10 field), so
a multi-year run gives the same ground temperatures whatever ``t_max_s`` was.
Each step ``n`` reports the borehole-wall and fluid temperatures averaged over
``[t_n, t_n + dt]``, including the response to that step's own load; with an
hourly load history the hourly means are the same for ``dt`` = 60, 600 or
3600 s. Below one hour the g-function alone is the straight line from zero to
its one-hour value and a borehole resistance has no heat capacity, which
would move the source temperature by 3 to 5 K at every start and stop. The
models therefore add, by default and from the inputs they already have, the
heat capacity of fluid, pipe and grout, the short-time wall response and the
fluid transit through the U-tube (``borehole_dynamics``; ``False`` gives the
steady borehole, and ``model.borehole_dynamics`` says which one is in use).
A compressor that runs for part of a step sees the fluid of its own run, so
its source temperature is continuous through thermostat switching. Bore
fields other than a rectangular grid are set up with :mod:`tmhp.borefield`.
All of this is described in :doc:`/concepts/shared/ground-response`.

.. figure:: ../../_static/g_function_curve.svg
    :name: gshpb-g-function-figure
    :alt: g-function vs ln(t/t_s) for three rectangular borehole
        field geometries: 1×1, 2×2, and 4×4.
    :align: center
    :width: 100%

    Dimensionless g-function for three rectangular borehole-field
    geometries. The 1 × 1 field is the single-borehole baseline;
    2 × 2 and 4 × 4 diverge as borehole-to-borehole thermal
    interference accumulates over the multi-year horizon. Generated
    by ``scripts/visualization/g_function_curve.py``.

Sink-side mechanics
===================

Single-node DHW tank, implicit per-step solve — the same demand-side
sink used by the ASHPB and the WSHPB. A step whose
implicit solve returns no root is solved again with the same energy balance
by bracketing over 0-200 °C; if the balance has no solution there the step is
taken explicitly with the whole heat rate (heat pump, draw-off, loss,
subsystems) and a ``tmhp._tank_solve.TankSolveWarning`` names it. The tank
temperature is not held at the mains temperature: a tank in a cold room cools
below it.

Every step reports the hot-water service: ``Q_dhw_request [W]`` is the
scheduled draw at the set point ``T_mix_w_out`` counted from the mains
temperature, ``Q_dhw_unmet [W]`` the part not delivered because the water
left the mixing valve below the set point (the tank was colder than it) or
a level-varying tank cut the draw. ``analyze_dynamic`` warns once
(``tmhp.dhw.DHWUnmetWarning``) when a run leaves demand unmet; see
:ref:`hot-water-service` for the run totals.

A step on which the thermostat called but the compressor could not run (an
off row with a ``failure_reason``), or ran below the nameplate duty
(``capacity_clamped == "max"``), is not reported while the run goes on.
``analyze_dynamic`` ends with one ``tmhp.OperatingLimitWarning`` that counts
such steps by limit and says what they did to the tank, and the same totals
are in ``df.attrs["operating_limits"]``; ``analyze_steady`` warns once about a
point that does not run or runs reduced (:ref:`operating-limit-warning`).

A tank whose level varies (``tank_always_full=False`` or
``prevent_simultaneous_flow``) follows the rules of the ASHPB
(:doc:`ashpb`, Sink-side mechanics): the draw stops at ``TANK_LEVEL_MIN``
(0.1 % of the volume), the make-up at full, and the reported
``tank_level [-]``, ``dV_tank_w_out [m3/s]`` and ``dV_tank_w_in [m3/s]``
are the ones the step's energy balance was solved with.
``dV_mix_w_out [m3/s]`` is then the mixed water delivered and
``dV_mix_w_out_unmet [m3/s]`` the demand the tank could not supply. Such a
run starts with ``tank_level_init`` of at least ``TANK_LEVEL_MIN``.

.. _gshpb-tank-backends:

Tank backends
-------------

The base GSHPB supports three values of ``tank_model``. Only ``"lumped"``
takes a subsystem: a model with an ``stc``, ``pv`` or ``uv`` argument, and
the solar and battery variants, refuse the multi-node tanks
(``NotImplementedError``). ``GSHPB_STC_tank``, for example, circulates
water through a collector and back into a single mixed tank. A multi-node tank
keeps its volume -- every litre drawn is replaced at once -- so it cannot
hold the draw and the make-up apart: ``prevent_simultaneous_flow=True`` with
``"stratified"`` or ``"hybrid"`` raises ``ValueError`` (use the lumped tank
for a level that falls during a draw):

.. list-table::
   :header-rows: 1
   :widths: 18 82

   * - ``tank_model``
     - Tank
   * - ``"lumped"`` (default)
     - One fully mixed node.
   * - ``"stratified"``
     - ``n_tank_nodes`` nodes (:class:`tmhp.stratified_tank.StratifiedTank`,
       sub-stepped to a Courant number of 1): smooth, numerically diffusive.
   * - ``"hybrid"``
     - The same nodes with a tracked thermocline
       (:class:`tmhp.hybrid_tank.HybridStratifiedTank`): a sharp front
       between drawn and stored water.

In the multi-node modes the condenser is a coil immersed in the tank:
``K_tank_hx`` spread evenly over the nodes, or all of it at
``condenser_node`` (0 = top). ``K_tank_hx`` is the conductance of the tank
heat exchanger at the circulation flow (1,141 W/K for the default machine);
it equals ``UA_tank_hx`` (2,000 W/K) only for a coil without circulating
water (``m_dot_w_rated=0``). Heat flows only into water colder than the
refrigerant:

- The coil exchanges while the compressor runs. Over a step node ``i``
  receives ``f·K_i·(T_end − T_i)⁺``, with ``K_i`` the node's share of
  ``K_tank_hx``, ``f`` the row's
  ``runtime_fraction``, ``T_i`` the node's end-of-step temperature and
  ``T_end`` the exchanger temperature at which the nodes receive the step's
  condenser heat ``Q_ref_tank``, solved by the tank step: the condensing
  temperature the run ends on. A node as hot as the refrigerant receives
  nothing and no node is heated past ``T_end``.
- The cycle condenses at the temperature that coil needs. With cold water
  at the bottom and hot water above the refrigerant temperature, only the
  cold nodes take heat and the cycle condenses near them, below what the
  mean tank temperature would give; in a mixed tank the two agree, and a
  one-node ``"stratified"`` tank reproduces ``"lumped"``.
- The cycle of a step is solved at the **mean** of the condensing
  temperatures its run passes through, as the lumped tank solves it at the
  mean tank temperature of the run: the power of a step is the power along
  that path, not the power at the temperature the run ends on. The mean is
  the thermostat's mean tank temperature of the run plus how far the coil's
  condensing level lies above the tank's mean, read from trial steps of the
  node model over the run. ``T_ref_cond_sat_l [°C]`` is that mean;
  ``T_ref_cond_sat_l_peak [°C]`` is the highest condensing temperature of
  the step (the level the run ends on when it warms its water), which is
  the one no heated water exceeds. A long step therefore pays for the
  condenser its run had: a coil over the whole tank, 55 to 65 °C without a
  draw, takes 0.403 kWh at 60 s steps and 0.402 kWh at 600 s, as the lumped
  tank does.
- The condensing temperature a step ends on is not taken above the
  condensing limit. A step whose heat would need more is held instead: the
  heat goes to the coil's nodes below the envelope stop and none is heated
  past it; if they cannot take all of it the row's ``runtime_fraction``,
  heat and power are what they took
  (``hp_stop_reason == "condensing_limit"``) and the thermostat call
  stands. It is the same run in the next step, not a new start.
- A coil that reaches its envelope stop while the mean the thermostat reads
  is at the upper set point (within 0.5 K) has satisfied the thermostat:
  the call ends and the tank cools to the lower bound before the next
  start, as in the lumped tank. The two coincide whenever the set point is
  the envelope's own -- a requested set point above the envelope stop is
  capped at it (R32: 65 to 58.0 °C) -- and the coil spans the tank.
- The water around the coil can reach the envelope stop (the tank
  temperature at which the nameplate duty condenses on ``T_cond_max``,
  above) while the mean the thermostat reads is still below the set point.
  The in-step thermostat stops the compressor when the coil's condensing
  level reaches the limit: after the run time at the nameplate duty that
  trial steps of the node model give for it (not at a mean temperature: with
  a large draw the coil's water warms while the mean falls). While the call
  stands it then holds the coil's water there: it runs the share of the rest
  of the step that delivers the heat the water loses (to the draw, the nodes
  below, the wall), never more than the nameplate duty at any moment -- when
  a cold front reaches the coil inside a long step the hold lasts until it
  would take more, and the compressor then runs flat out while the coil's
  water cools. The row is a normal
  one (``failure_reason == "none"``, ``hp_stop_reason ==
  "condensing_limit"``), and the condensing temperature never needs to go
  above the limit. With a top coil, R290, over 6 h the heat delivered agrees
  from 60 s to 600 s steps (0.240 kWh), and so does the electricity (0.0886
  and 0.0885 kWh).

Results of a multi-node tank agree between 60 s and 600 s steps within
about 2 % of heat and 5 % of electricity, the lumped tank's own margin
(``tank_model="stratified"`` with a top coil, R290, mixed water drawn at
6 L/min for an hour: the tank gives 206 and 210 L of it and is refilled
with as much as it gives; 5.85 and 5.98 kWh of heat, 2.06 and 2.13 kWh of
electricity). What remains is the node model's time
resolution: the cold front of a draw smears faster in long steps
(``docs/tank_backends/tank_backends.md``). The trial steps that read the
coil's level draw what the step itself does (the mixing valve takes more
tank water as the top cools), and the top node ends a step at the envelope
stop at most.

The thermostat reads the volume-average temperature ``T_tank_w [°C]``, so
on/off timing and delivered heat follow the lumped tank; with a coil that
reaches the top, the top node can sit several kelvin above
``T_tank_w_upper_bound`` while staying below ``T_cond``. Its tank balance
draws the hot water from the top node, not at the mean: the two take the
same heat while both are above the mixing set point, and a tank a draw has
left cold under a hot top still gives the scheduled heat (the lumped
balance would give lukewarm water, and a mean that rises while the tank's
falls). Hot water leaves
from the top: the mixing valve, ``T_mix_w_out``, ``Q_tank_w_out`` and
``X_tank_w_out`` use ``T_tank_w_out [°C]``, the temperature of the water that
left during the step. The multi-node modes add ``T_tank_w_out``,
``T_tank_w_top``, ``T_tank_w_bottom`` and ``T_ref_cond_sat_l_peak`` to the
result, and ``Q_tank_loss``
is the wall loss of the node profile. Each run closes
``Σ Q_ref_tank·dt = C_tank·ΔT_tank_w + Σ ρc·dV_tank_w_out·(T_tank_w_out −
T_tank_w_in)·dt + Σ Q_tank_loss·dt``. The storage exergy ``Xst_tank`` is still
evaluated at the mean temperature.

Composed variants
=================

The tank-side variants are composed the same way as the ASHPB's
(:doc:`ashpb`), from the subsystems of :doc:`/concepts/shared/subsystems`.
The ground-side STC variants route collected solar heat into the borehole
field instead of, or in exclusive alternation with, the tank. For a day run through a GSHPB with a routed collector, and the keys
the variants add to the results, see :doc:`/models/solar-and-battery`.

.. tab-set::
   :class: composition-tabs

   .. tab-item:: Base

      The standalone GSHPB: borehole-field g-function source, R290 cycle,
      DHW tank charge.

      .. code-block:: python

         from tmhp import GroundSourceHeatPumpBoiler

         gshpb = GroundSourceHeatPumpBoiler(
             ref="R290",
             N_1=1, N_2=1,
             H_b=150.0,
         )
         result = gshpb.analyze_steady(
             T_tank_w=55.0,
             T_source=10.0,
             Q_ref_tank=8_000,
         )

   .. tab-item:: + STC preheat

      Adds a flat-plate STC that preheats mains water entering the
      tank. Reduces the tank-charge duty the heat pump has to deliver.

      .. code-block:: python

         from tmhp import GSHPB_STC_preheat
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_preheat(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + STC tank loop

      A pumped collector loop draws tank water, heats it and returns it,
      under a differential controller with a storage high limit
      (``T_stc_tank_max``, 85 °C).

      .. code-block:: python

         from tmhp import GSHPB_STC_tank
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_tank(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + STC ground

      STC injects collected heat into the borehole loop for seasonal
      ground charging; the DHW tank balance remains heat-pump-only.

      .. code-block:: python

         from tmhp import GSHPB_STC_ground
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_ground(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + STC routed

      A per-step router sends solar heat either to the tank or to the
      borehole field. The default policy serves a cold tank first, then
      charges the ground.

      .. code-block:: python

         from tmhp import GSHPB_STC_routed
         from tmhp.subsystems import SolarThermalCollector

         stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0)
         model = GSHPB_STC_routed(stc=stc, ref="R290", N_1=1, N_2=1, H_b=150.0)

   .. tab-item:: + PV / ESS

      Photovoltaic generation + ESS preferentially feeds the
      compressor and auxiliaries.

      .. code-block:: python

         from tmhp import GSHPB_PV_ESS
         from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem

         model = GSHPB_PV_ESS(
             pv=PhotovoltaicSystem(),
             ess=EnergyStorageSystem(),
             ref="R290",
             N_1=1, N_2=1, H_b=150.0,
         )

The solar preheat circuit
-------------------------

:class:`~tmhp.GSHPB_STC_preheat` heats the incoming mains water before it enters the tank.

The solar tank loop
-------------------

:class:`~tmhp.GSHPB_STC_tank` circulates water through a solar collector to heat the tank.

.. _stc-to-ground-loop:

Solar heat to the ground loop
-----------------------------

Besides ``Q_solar_ground`` the result carries the collector columns of the tank
variant (``Q_sol_stc``, ``Q_stc_w_in``, ``Q_stc_w_out``, ``Q_stc_pump_w_out``,
``Q_l_stc``, ``T_stc_*``, ``dV_stc``, ``E_stc_pump``), so the collector balance
``Q_sol_stc = (Q_stc_w_out - Q_stc_w_in) + Q_l_stc`` and
``Q_stc_w_out - Q_stc_w_in = Q_solar_ground`` can be checked step by step.
The loop runs inside the ``preheat_start_hour``–``preheat_end_hour`` window
when the collector controller allows it (outlet at least ``dT_stc_off`` above
the borehole wall, gain above the pump power). The freeze protection and the
stagnation lock-out described in :doc:`/concepts/shared/subsystems` apply
(``stc_freeze_protected [-]``, ``stc_stagnation_lockout [-]``): the loop does
not run while the idle collector is below ``T_stc_freeze`` or the borehole
wall is below 0 °C (the loop carries water; ``T_stc_freeze=None`` for an
antifreeze loop), and a collector that idled above ``T_stc_lockout`` while
the clock window was closed is not started until it has cooled.

See :class:`~tmhp.GSHPB_STC_ground` for the constructor parameters.

.. _stc-routed-between-tank-and-ground:

Solar heat routed between tank and ground
-----------------------------------------

The result carries the same collector columns as :class:`~tmhp.GSHPB_STC_tank`.
While the collector is active, every step closes
``Q_sol_stc = (Q_stc_w_out - Q_stc_w_in) + Q_l_stc`` and
``Q_stc_w_out - Q_stc_w_in = Q_solar_tank + Q_solar_ground`` (one of the two is
zero). On the tank route the collector is reported at the solved tank
temperature, i.e. the heat that entered the tank balance, and charging stops
at ``T_stc_tank_max`` within the step as in :class:`~tmhp.GSHPB_STC_tank`.
A router that returns ``"off"`` in strong sun leaves the collector idle: at
or above ``T_stc_lockout`` the loop is then locked out
(``stc_stagnation_lockout [-]``) and neither route runs until the collector
has cooled.

See :class:`~tmhp.GSHPB_STC_routed` for the constructor parameters.

Solar power and a battery
-------------------------

Routing and balances are the same as for :class:`~tmhp.ASHPB_PV_ESS` (see
:doc:`/concepts/shared/subsystems`): no grid export (surplus is ``E_dump``), every loss is a column
(``Q_l_ctrl``, ``Q_l_inv``, ``Q_l_ess``) and each step closes
``E_pv_out = Q_l_ctrl + E_pv_to_inv + E_ess_chg + E_dump`` and
``E_tot = E_inv_out + E_grid_import`` with ``E_tot = E_cmp + E_pmp + E_uv``.

See :class:`~tmhp.GSHPB_PV_ESS` for the constructor parameters.
