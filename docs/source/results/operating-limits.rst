Operating limits
================

Reading ``capacity_binding``
----------------------------

A running result with ``capacity_clamped == "max"`` delivered less than it was
asked for: ``Q_max [W]`` is the duty delivered and ``Q_request [W]`` the duty
requested. ``Q_max [W]`` is a magnitude, while ``Q_request [W]`` keeps the
sign of the request, negative for heating in ``AirSourceHeatPump`` and
``GroundSourceHeatPump``, so compare ``Q_max [W]`` with
``abs(Q_request [W])``. One case differs: an ``AirSourceHeatPump`` asked with
``request_basis="sensible"`` takes ``Q_request [W]`` as the room's net
sensible heat, while ``Q_max [W]`` stays the refrigerant-side heat of the
indoor coil. Compare ``abs(Q_request [W])`` with ``Q_room_sensible [W]``, the
net sensible heat the room gave up or received; ``Q_unmet [W]`` is the
shortfall on that basis. ``capacity_binding`` names the limit that held the
delivered duty down. Find the value in the table, then change what the last
column names. A result that was not reduced carries ``None`` (an empty cell in
a data frame), except at the speed ceiling (``"compressor"`` below). A unit
that did not run at all reports a ``failure_reason`` instead; look it up in
:doc:`/results/failure-reasons`.

.. list-table::
    :header-rows: 1
    :widths: 24 38 38

    * - ``capacity_binding``
      - The limit it reached
      - What to change
    * - ``"discharge_temperature"``
      - The compressor discharge temperature reached ``T_dis_max``, at the
        set superheat ``dT_superheat`` capped at the evaporator approach minus
        ``dT_hx_min`` and never below 0 K. By default the suction stays dry:
        the superheat is not lowered and the suction is not wetted to hold the
        limit.
      - Reduce the temperature lift: a lower tank or supply temperature, or a
        warmer source. Use a refrigerant that discharges cooler (R290,
        R134a), or pass ``T_dis_max`` for a compressor with another limit.
        ``x_suction_min`` below 1 describes a compressor that cools its
        suction to hold the limit (:ref:`suction-cooling-option`).
    * - ``"condensing_temperature"``
      - The condensing temperature reached ``T_cond_max``, the top of the
        compressor envelope.
      - Lower the temperature the heat is delivered at (the tank set points of
        a boiler). Use a refrigerant with a higher limit (R290, R134a), or
        pass ``T_cond_max`` for a compressor with another limit.
    * - ``"pressure_ratio"``
      - The compressor pressure ratio reached ``PR_cycle_max``, the
        single-stage limit.
      - Reduce the temperature lift, or pass ``PR_cycle_max`` for a
        compressor with another limit.
    * - ``"source_fluid_freezing"``
      - The source-loop liquid reached its operating limit, its freezing
        point plus 3 K.
      - Use an antifreeze mixture, or a stronger one
        (``source_fluid="MEG-30%"``), or take less heat from the source.
    * - ``"outdoor_coil"``
      - The outdoor coil of the ASHPB (air-to-water) cannot absorb the
        evaporator duty at the fan's largest airflow.
      - Reduce the request, or give the outdoor coil and fan of the actual
        unit (``LMTD_ou_rated``, ``dV_fan_a_max``).
    * - ``"source_heat_exchanger"``
      - The source heat exchanger cannot absorb the evaporator duty at the
        approach temperatures the search admits.
      - Reduce the request, raise the source temperature or flow, or enlarge
        the source heat exchanger.
    * - ``"cycle"``
      - A coil is at its largest airflow and at the widest approach
        temperature the search admits (``dT_approach_bounds``).
      - Reduce the request, or size the machine for it with ``hp_capacity``,
        which scales the coils and the compressor. Widen
        ``dT_approach_bounds`` if the coil is meant to run a larger approach.
    * - ``"compressor"``
      - The compressor runs at its speed ceiling ``rps_max``. A request met
        at that speed without any reduction reports the same value.
      - Size the machine for the load with ``hp_capacity``, reduce the
        request, or pass ``rps_max`` for a compressor that turns faster.

An off row at the speed floor (``failure_reason == "compressor_min_speed"``)
carries ``capacity_clamped == "min"``: the least duty the unit delivers is
more than the request, and ``Q_min [W]`` is that least duty. Its
``capacity_binding`` names the limit that set the least duty:
``"compressor"`` when it is the compressor at ``rps_min``, another value of
the table, such as ``"discharge_temperature"``, when that limit held the
bottom of the range. Each limit is described in the sections below.

Ground-loop API and migration
-----------------------------

GSHP and GSHPB accept independent field-total values in L/min:

* ``ground_flow_ref_lpm``: fixed normalization flow of the loop water.
* ``ground_flow_constant_lpm``: actual constant-flow setpoint (defaults to ref).
* ``ground_flow_min_lpm`` and ``ground_flow_max_lpm``: variable-flow limits.

For example, a study that keeps the normalization flow and the constant setpoint at
24 L/min and lets the flow vary over 9.6–36 L/min passes 24, 24, 9.6 and
36 L/min. A 36 L/min candidate then has ratio 1.5 to the unchanged 24 L/min
normalization flow, and the constant strategy always uses 24 L/min. Keep constant
setpoints within the declared control interval; the normalization flow remains a
normalization and interpolation anchor. Do not infer an additional hardware
cap from it. Keep prescribed variable candidates inside the
explicit interval; only floating-point endpoint rounding is tolerated.

The ``dV_b_f_lpm`` and ratio-limit constructor inputs are deprecated adapters
and issue a ``DeprecationWarning`` when given. The absolute inputs take precedence.
Omitting all absolute inputs gives the default normalization flow, the same
capacity-based rule for both families: ``0.75 × hp_capacity / (ρc × 3 K)``,
with ``ρc`` the volumetric heat capacity of the loop liquid. With the default
loop liquid, 25 % ethylene glycol (``source_fluid="MEG-25%"``), that is
15.4 L/min for the default 4 kW GSHP and 30.8 L/min for the default 8 kW GSHPB
(14.3 and 28.7 L/min with water); see
:ref:`GSHP capacity defaults <gshp-defaults>`. The default ratio interval is
0.2–1.2 of that normalization flow. ``dV_b_f_m3s`` remains a
normalization-flow attribute for compatibility, never the final candidate's
mutable state.

``analyze_steady(..., ground_flow_lpm=24)`` forces an actual candidate; the
``ground_flow_ratio`` argument is a deprecated adapter that gives the flow as a
ratio to the normalization flow. Results expose ``ground_flow [m3/s]``, ``ground_flow_ratio``,
``ground_flow_at_min`` and ``ground_flow_at_max``. The result key
``dV_bhe_f [m3/s]`` is the same flow as ``ground_flow [m3/s]``;
``ground_flow_ratio`` is that flow over the normalization flow. A failed candidate
reports zero delivered flow and NaN ratio/COP, while retaining candidate diagnostics.

Internally, the optimizer varies actual volume flow [m3/s]. Pump pressure drop
uses actual flow. Rb* interpolation uses branch mass flow [kg/s] and pins the
resistances at the normalization flow and at the set point; no normalization
denominator enters the Rb* physics. Grid bounds cover the control interval and
compatibility anchors. Ground UA scales from fixed water and refrigerant
normalization flows and may exceed its value at those flows: the ratio to them
is not clamped at one.

``ground_flow_control="optimal_power"`` always computes the pump power with
the hydraulic pump model. With that model on for the constant control as well
(``hydraulic_pump=True``), forcing ``"optimal_power"`` with ``ground_flow_lpm``
to the constant setpoint gives the operating point of
``ground_flow_control="constant"``: the same ground UA, effective borehole
resistance, refrigerant flow, compressor pressures, and pump, compressor and
total power.

Indoor approach search domain
-----------------------------

GSHP exposes ``indoor_approach_min_K`` / ``indoor_approach_max_K`` separately
from airflow limits. Defaults are 1–25 K. An expanded water-flow interval can
require an indoor approach above 20 K to close the HX while respecting the
compressor pressure-ratio floor. For example, cooling a room at 26 °C
uses 1–25 K (minimum evaporating temperature 1 °C). These are numerical cycle
search limits, not airflow or water-flow limits; declare them alongside
the control envelope. With a custom fan curve, that case has a feasible point at
PLR 0.3 and 36 L/min, with an indoor approach above 20 K. With the generic fan
minimum of 15 %, it has no steady solution at PLR 0.3: the pressure-ratio floor
and both HX duties cannot be satisfied together. The result is an
infeasible requested point, with no cycling model or constraint relaxation.

Fan API and migration
---------------------

ASHP accepts ``dV_ou_fan_a_rated/min/max`` and ``dV_iu_fan_a_rated/min/max``;
GSHP accepts the indoor trio; ASHPB accepts ``dV_fan_a_rated/min/max`` [m3/s].
The rated airflow is also the normalization airflow: the coil UA and the fan
power scale from it (the :doc:`naming rules </contributing/naming>` say what
``rated`` and ``ref`` mean). The older ``*_ref`` names are deprecated aliases
of ``*_rated`` and issue a ``DeprecationWarning``; when both are given, the
older name wins. Cross-sectional area and the fan power at the normalization
airflow are computed at that fixed airflow, independently of the solver limits.

The common HX solver accepts ``dV_fan_ref/min/max`` plus
``custom_fan_curve``. The generic ASHRAE Appendix G Method 2 correlation is
used only over 0.15--1.0 of the normalization airflow. Requested limits below/above
that range are intersected with it; incompatible limits raise ``ValueError``.
``calc_fan_operating_point`` exposes actual flow, power and
``fan_flow_min_limit`` / ``fan_flow_max_limit``. A nondefault user polynomial
or explicit ``curve_type="custom"`` marks a custom model whose validity and
limits are the caller's responsibility; that model may allow max > ref.
The normalization airflow and the hardware maximum remain independent inputs.

Constant-speed fans
~~~~~~~~~~~~~~~~~~~

A single-speed (or single-stage) fan is ``min == max``: pass
``dV_*_fan_a_min=dV_*_fan_a_max=<flow>`` and set the normalization airflow
``dV_*_fan_a_rated`` to the same flow, so the coil UA and the fan
power are normalised at the flow the fan actually runs at. Equal limits are
accepted by ``resolve_fan_flow_limits`` for every fan; ``min > max`` and a zero
maximum remain input errors, and the generic ASHRAE curve still requires the
flow to lie inside 0.15--1.0 of the normalization airflow. The coil cannot change its
airflow, so a duty is carried only through the approach temperature: ASHPB,
GSHP and ASHP solve that single approach (the band of approaches the fan can
serve collapses to a point) and report the duty exactly. A request the coil
cannot carry is answered as for a variable fan: the unit runs at a smaller
duty when its search finds one that runs (``capacity_clamped == "max"``).
ASHPB runs at the duty its search of smaller duties finds the coil to carry
(``capacity_binding == "outdoor_coil"``); ASHP and GSHP whose indoor fan is
the constant one run at the duty the indoor coil carries (``capacity_binding
== "cycle"``). A request below the least the coil carries at its one airflow
has no operating point, and a smaller duty does not help: the unit is off with
``failure_reason == "hx_not_converged"`` (ASHPB: ``failure_detail ==
"outdoor_coil_excess_at_min_airflow"``).

A constant-speed fan sits at both limits, so both ``ou_fan_flow_min_limit`` and
``ou_fan_flow_max_limit`` (``iu_*`` for an indoor fan) are true; the direction in which a
coil duty misses is in ``capacity_margin_W`` of the coil solve. Fan power is the
power curve evaluated at the flow ratio, so at the normalization airflow it is
``curve(1)`` times the fan power given for that airflow: 0.998262 for the default single-zone
VAV surrogate and 0.9991 for the ASHRAE correlation. Pass
``vsd_coeffs={"c1": 1, "c2": 0, "c3": 0, "c4": 0, "c5": 0, "curve_type": "custom"}``
for a power that is exactly the rated value at every flow.

``AirSourceHeatPump`` has two coils and searches two approach temperatures.
With one constant-speed fan the feasible approaches lie on a curve, with two on
a single point, and neither a grid nor a simplex lands on a set of zero width.
The model therefore nests two band solves: the coil with the narrower fan range
is closed first (its approach is a root of that coil's capacity margin), and
the other coil's band is solved at that solution and searched for the least
electrical input per unit of heat. Both fans fixed costs about 30 cycle
evaluations (0.3 s); one fixed fan about 80 (under 1 s). A fan that can
modulate over less than 2:1 (``NARROW_FAN_FLOW_RATIO``) uses the same search to
seed the ordinary one whenever the coarse pre-scan finds no operating point.

.. note::

   With a constant-speed fan the approach-temperature search domain
   (``dT_approach_bounds``, 1--30 K by default) is the only freedom the coil
   has, so it can become the capacity limit: the largest duty is then what the
   coil carries at the upper bound, reported with ``capacity_clamped == "max"``
   and ``capacity_binding == "cycle"``. The ceiling is one least-lift solve
   (:meth:`tmhp.AirSourceHeatPump.max_capacity`); widen the bounds if the coil
   is meant to run a larger approach.

The empirical equation is

.. math::

   P^* = 0.0013 + 0.1470x + 0.9506x^2 - 0.0998x^3,\quad
   x=\dot V_{actual}/\dot V_{ref}.

Source: ANSI/ASHRAE/IES Standard 90.1-2016 Appendix G,
`Table G3.1.3.15 Method 2 <https://ashrae.org/file%20library/technical%20resources/standards%20and%20guidelines/standards%20addenda/90.1-2016/90_1_2016_be_bm_bn_bo_bp_br_bs_bu_bv_cf_cl_cm_cq_ct_cu_cv_cw_cy_20210324.pdf>`_.
Method 1's rounded table gives approximately 0.03, 0.30 and 1.00 power at
0.1, 0.5 and 1.0 airflow. Raw table parity is separate from operating bounds.
`ASHRAE 2025 Fundamentals Chapter 19 <https://handbook.ashrae.org/Handbooks/F25/IP/F25_Ch19/F25_Ch19_ip.aspx>`_
describes measured/regressed fan curves and cautions against extrapolation
below a minimum ratio, with 0.15 as an example. This motivates the generic
control assumption; it is not universal heat-pump hardware data.
`90.1-2022 Addendum u <https://www.ashrae.org/file%20library/technical%20resources/standards%20and%20guidelines/standards%20addenda/90_1_2022_u_20241231.pdf>`_
adds supporting 15% turndown evidence for multizone VAV. The informative
foreword discusses 16% power at 15% airflow; this is not a normative 16%
requirement. Amended Section 6.5.3.2.1(b) deletes the old 30% power sentence
without inserting a 16% sentence. Its minimum-airflow provision includes
the design minimum outdoor-air rate and is an upper limit on the selectable
minimum, not a universal command to clamp every fan to at least 15%.
Single-zone VAV is outside the foreword's described change. No universal
heat-pump electrical floor is inferred or added. The generic 0.15--1.0
envelope remains a TMHP modeling choice. Direct equation values at
x=0.10/0.15/0.50/1.00 are 0.0254062/0.044401675/0.299975/0.9991, without
renormalizing coefficients.

``calc_UA_from_dV_fan`` takes the normalization airflow as the ``dV_fan_ref`` keyword or
as its rated positional argument. UA scaling stays independent of fan power bounds
and permits ratios above one for custom curves. Fan-power dictionaries accept
``fan_ref_flow_rate`` / ``fan_ref_power`` plus rated/design aliases,
and optional ``fan_min_flow_rate`` / ``fan_max_flow_rate``. HX solvers report
bounded actual airflow and signed duty residuals. A clamp with unmatched heat
remains infeasible and cannot enter a finite optimization objective.

WSHPB has no fan, so none of these airflow limits apply to it: the
conductances of its source-water and tank heat exchangers are set at
construction, as ``hp_capacity`` over their rating-point LMTDs
(``LMTD_water_rated`` and ``LMTD_tank_hx_rated``, defaults when they are not
given).

Compressor operating envelope
-----------------------------

The five families share one envelope, defined in
:mod:`tmhp.compressor_envelope`. A result reported as running
(``hp_is_on``, ``converged``, ``failure_reason == "none"``) satisfies all
of it.

.. list-table::
    :header-rows: 1
    :widths: 22 30 48

    * - Limit
      - Default
      - Rule
    * - ``T_dis_max`` (constructor, keyword)
      - ``"auto"``: the refrigerant's value in ``DISCHARGE_TEMP_MAX_C``
        (R32 150 °C, every other refrigerant 135 °C; 135 °C for a fluid
        outside the table). ``None`` switches the check off; a number sets
        it.
      - Compressor protection settings: Danfoss SH (R410A) discharge gas
        ≤ 135 °C; Danfoss PSH (R410A/R454B) wet injection from 121 °C,
        safety maximum 135 °C; Danfoss DSF (R32) external discharge-gas
        protection opening at ≤ 150 °C. Unit controllers act earlier on the
        discharge *pipe* (Daikin room units: frequency drop from about
        100 °C, stop at 110–120 °C). The model uses the protection value: its
        discharge temperature is that of the gas leaving the compressor, from
        the energy balance with the map's shell heat loss
        ``Q_cmp_loss = f_loss E_cmp`` (:doc:`/concepts/shared/compressor`), not
        the pipe temperature a
        unit controller reads. A point above the limit is not an operating
        point.
        Only the R410A and R32 values rest on a protection value published
        for the fluid; the others are assumed.
    * - ``x_suction_min`` (constructor, keyword)
      - 1.0 for every refrigerant: the suction stays dry (``None`` and
        ``"auto"`` read as 1.0). A number in (0, 1) switches the
        discharge-temperature control on.
      - Lowest vapour quality the suction may have. Below 1 a point above
        ``T_dis_max`` is held at it by a smaller superheat and then a wet
        suction (below). No value has an established basis, and compressor
        reliability is not evaluated.
    * - ``PR_cycle_max``
      - 11 for every family.
      - Single-stage scroll hardware limit. Higher ratios are two-stage or
        injection machines. It binds at high lift inside the discharge
        limit: the default 15 kW ASHPB with R290, asked for 15 kW
        at −20 °C outdoor against a 65 °C tank, is held at 5.72 kW by it.
    * - ``rps_max``
      - ``None``: ``max(120, 1.5 × rps_rated)``.
      - The rated speed is solved first over ``[rps_min, 150]``. 120 rev/s is
        the top of variable-speed scroll and rotary ranges and a property of
        the compressor, not of the nameplate
        (:func:`tmhp.compressor_envelope.default_rps_max`); the scored
        catalogues run at up to 2.12 × their rated speed (WH-WXG09ME8 at
        −15 °C outdoor and 65 °C leaving water, 74.5 rev/s). A machine rated
        above 80 rev/s keeps 1.5 × its rated speed, the catalogue
        maximum-to-rated capacity ratio. No default machine is rated that
        high: the fastest is the GSHPB, rated at B0/W55 at
        66.6 rev/s with its default R290 and 71.8 rev/s with R134a, so every
        default machine has ``rps_max`` = 120 rev/s. A user value is kept.
    * - ``rps_min``
      - 15 rev/s
      - The speed floor: a request below the least duty the compressor
        delivers there leaves the unit off (:ref:`compressor-min-speed`).
    * - ``T_cond_max`` (constructor, keyword)
      - ``"auto"``: by refrigerant (table below), never above the dew point
        at 0.9 of the critical pressure. ``None`` switches the check off; a
        number sets it.
      - The top of the compressor envelope: the highest condensing pressure,
        stated as its saturation temperature. A point above it is not an
        operating point; see *Condensing limit* below.

Condensing limit (``T_cond_max``)
---------------------------------

Every published compressor envelope ends at a maximum condensing temperature,
which is a maximum high-side pressure: the shell, the scroll set and the motor
are built for it and the unit's high-pressure switch stops the compressor just
above it.

.. list-table::
    :header-rows: 1
    :widths: 14 10 76

    * - Refrigerant
      - Default
      - Basis (upper end of the high-side working range of compressors sold for the fluid)
    * - R410A
      - 65 °C
      - Copeland ZP*K3E/K5E application envelope tops at about 65.5 °C
        (replacement guidelines C050202, fig. 2); Danfoss PSH019–039 "65 °C
        saturated condensing temperature"; Danfoss DSH working range to
        41.7 bar(g) = 64.9 °C (extended models 68 °C).
    * - R32
      - 65 °C
      - Danfoss DSF090 working range high side to 43 bar(g) = 65.2 °C;
        Copeland YP (R32) is stated to cover the field of application of
        the R410A scrolls.
    * - R407C
      - 65 °C
      - Danfoss HHP heat-pump scrolls: working range high side to
        27.4 bar(g) = 65.0 °C dew point (Copeland ZR envelope: about 67 °C).
    * - R290
      - 75 °C
      - Copeland ZH04KCU–ZH16KCU heat-pump scrolls: high-side PS 28 bar(g)
        = 76.0 °C (Danfoss VZN: working range to 31.5 bar(g) = 82 °C).
    * - R134a
      - 80 °C
      - Danfoss VZN with R513A, the R134a pressure class: working range high
        side to 25.9 bar(g), 81.0 °C as R134a.
    * - R1234yf
      - 75 °C
      - No envelope published for this fluid was found; the R134a pressure
        class would allow 83.3 °C. 75 °C is about 20 K below the critical
        point, as for R290.
    * - R1234ze(E)
      - 90 °C
      - Danfoss PSG605–800: working range to 25.3 bar(g) = 93.0 °C.
    * - R600a
      - 100 °C
      - Danfoss PSG605–800: working range to 19.6 bar(g) = 102.0 °C.
    * - R717
      - 70 °C
      - The 40 bar class of ammonia heat-pump compressors (GEA Grasso V HP,
        39 bar, hot water about 70 °C); 50 and 63 bar machines reach
        82–95 °C.
    * - any other
      - dew point at 0.9 × ``P_crit``
      - No published envelope reaches it, and next to the critical point the
        condenser has almost no latent heat left. R744 gets 26.4 °C: its
        heat pumps are transcritical, which the subcritical cycle does not
        describe.

The check compares pressures: a running state is outside when its condensing
pressure exceeds the dew pressure at ``T_cond_max`` (by more than the pressure
of ``CONDENSING_TOL_K`` = 0.01 K). For a zeotropic blend the envelope
temperature is the dew point while the cycle's own condensing temperature is
the bubble point, lower by the glide: R407C reaches the 65 °C limit when
``T_ref_cond_sat_l`` is 61.2 °C. It is judged before the discharge
temperature, since it does not depend on the efficiency model.

The condensing temperature is the demand-side temperature plus the condenser
approach, and the approach shrinks with the duty, so the limit is answered
like the other limits a smaller duty cures:

* **ASHP, GSHP** — a candidate above the limit is rejected inside the
  operating-point search. When that leaves a capacity ceiling the family
  cannot name (``"cycle"``), the same request is solved once more without the
  limit; a ceiling that then rises is reported with
  ``capacity_binding == "condensing_temperature"``. With no deliverable duty
  the result is the off state with
  ``failure_reason == "condensing_temp_above_max"``.
* **ASHPB, GSHPB, WSHPB** — the solved operating point is checked;
  ``analyze_steady`` and each dynamic step then run at the duty that condenses
  on the limit, with ``capacity_clamped == "max"`` and
  ``capacity_binding == "condensing_temperature"``. That duty is not searched
  with the ladder and bisection of the other limits: the refused request and
  the lowest duty of the ladder give two points of the condensing temperature
  over the duty, the secant gives the duty on the limit, and one solve
  confirms it (exactly, for a mixed tank whose approach is ``Q / UA``; a
  stratified tank's coil-side water warms with the duty, and the secant is
  repeated). Three cycle solves for a step that runs against the limit, two
  for one that cannot run. When the tank itself is at the limit no duty runs:
  the off state with ``failure_reason == "condensing_temp_above_max"``.
* A machine whose **rating point** condenses above the limit is refused at
  construction (``ReferenceStateError`` naming the standard, the condensing
  temperature and ``T_cond_max``): the nameplate cannot be defined outside the
  envelope. An 8 kW R410A boiler with a 500 W/K tank coil (16 K approach,
  71 °C at W55) is such a machine.

The thermostat band at the cut-out
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The thermostat band is capped at the envelope's cut-out. A boiler whose
upper set point lies above what its compressor reaches does not charge the
tank to it; a real controller stops at the unit's maximum. A dynamic step
stops the compressor at the cut-out inside the step whatever the band. The
row says what stopped the compressor in its step: ``hp_stop_reason ==
"condensing_limit"`` where the cut-out stopped it while the thermostat would
still have run it (its call stands, or a minimum run time has not passed),
``None`` where the thermostat ended the run itself, as at an upper set point
capped at the cut-out. With an upper set point above the
cut-out the call would still stand there, and the compressor would hold the
tank at the cut-out against its losses instead of ending the call and letting
the tank cool to the lower set point. The thermostat therefore has to know
that temperature, and at construction
(:func:`tmhp.compressor_envelope.limit_tank_setpoints_to_envelope`):

* the cut-out is the tank temperature at which the nameplate duty condenses
  on the limit, ``T_cond_max`` (as the cycle's bubble point) less
  ``hp_capacity / K_tank_hx`` (``K_tank_hx``: the heat the tank heat
  exchanger carries per kelvin of condensing temperature above the tank
  water) -- with the default tank heat exchanger 57.9 °C for R410A, 58.0 °C
  for R32 and 68.0 °C for R290, the same at every capacity and in all three
  boiler families;
* a ``T_tank_w_upper_bound`` above it is replaced by it, and a
  ``T_tank_w_lower_bound`` that is not below it is moved down to keep the
  width of the band (the ASHPB's 60–65 °C becomes 52.9–57.9 °C with R410A);
* a ``UserWarning`` says what was changed, and
  ``T_tank_w_setpoints_requested`` keeps the values asked for.

Up to the cut-out the machine runs at its nameplate duty and the thermostat
ends the run inside the step, as at any set point: the 8 kW R410A ASHPB
with its default 151 L tank, one hour from 50 °C at 10 °C outdoor
without a draw, delivers 1.40 kWh of heat and stops at 57.9 °C with 60 s and
with 600 s steps alike. Its upper set point is the capped one, so the
thermostat ends those runs and no row has a ``hp_stop_reason``. A set point
inside the envelope is untouched and nothing warns -- 65 °C with R290 or
R134a, which is why ASHPB, GSHPB and WSHPB default to R290. A step whose run
would pass the cut-out -- an upper set point moved above it after
construction, or a minimum run time -- stops at the cut-out in the same way,
with no duty reduction, and the cut-out stops it in every step while the call
stands: the same boiler with its upper set point moved to 65 °C after
construction holds the tank at 57.9 °C, running for a small part of each step,
and every row from the one in which it gets there has
``hp_stop_reason == "condensing_limit"``, with 60 s and with 600 s steps.
The duty reduction above serves
``analyze_steady`` and a stratified tank whose coil-side water is hotter than
the sensor.

Charging past the cut-out at reduced duty
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The option is ``condensing_limit_control="reduce_duty"`` on ASHPB, GSHPB and
WSHPB; the default ``"stop"`` is everything above. The cut-out is where the
*nameplate* duty meets the limit. A fixed-speed unit stops there. An inverter unit lowers
its frequency and keeps charging at a smaller duty; ending the charge at the
nameplate cut-out understates the temperature such a unit reaches on the heat
pump alone (R32, 15 kW: 58.0 against about 63 °C). With ``"reduce_duty"`` a
dynamic run charges on past the cut-out at a duty that falls along a straight
line in the tank temperature (:doc:`/concepts/shared/condensing-limit-charging`
derives that line and says where it applies).

Suction state at the discharge limit
------------------------------------

By default the suction is dry at the set superheat ``dT_superheat`` (5 K),
capped at the evaporator approach minus ``dT_hx_min``, and nothing moves it to
hold ``T_dis_max``: a candidate operating point whose discharge is above the
limit is outside the envelope, and each family answers it as
:doc:`/concepts/shared/compressor` describes (*Answering a point outside the
envelope*): a smaller duty, or the unit off with
``failure_reason == "discharge_temp_above_max"``.

With ``x_suction_min`` below 1 such a candidate is solved again with the
superheat lowered towards 0 K and then with a two-phase suction, down to that
quality; only a candidate still above the limit there is answered as above.
Rows the control acted on carry ``discharge_control`` ``True``, with
``dT_ref_superheat [K]`` and ``quality_ref_cmp_in [-]``. The option uses
compressor maps fitted to dry suction and does not evaluate whether a
compressor tolerates the wet suction; :ref:`suction-cooling-option` describes
it with an example. Liquid and vapour injection are not modelled.

A dynamic step solves its cycle once, at one tank temperature, so the
discharge limit is not followed inside the step, and a long step can heat a
tank past the temperature at which the limit refuses every duty. Charged for
one hour from 40 °C at −15 °C outdoor, the default 15 kW R32 boiler reaches
57.8 °C in one 3600 s step and 47.3 °C in 60 s steps.

Efficiency outside the map data
-------------------------------

Steady results of every family carry ``efficiency_extrapolated`` (bool):
the point lies outside the data of a default efficiency map (30–110 rev/s and
the hull in pressure ratio and evaporating temperature). With shape factors in
``compressor_scale`` the overall-efficiency map is checked at the transformed
speed and pressure ratio.

The efficiency maps have no floor of their own: a nonpositive value makes the
point infeasible by the range rule, and the lower side of the envelope is the
discharge-temperature limit alone. No failure reason or binding names an
efficiency floor.

With the defaults the discharge limit binds on catalogue points of the R32
units of :doc:`/validation/index`; :ref:`discharge-limit-against-catalogues`
counts them.
