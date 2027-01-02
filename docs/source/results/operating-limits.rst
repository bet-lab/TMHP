.. index:: ! maximum capacity, ! capacity limit

Operating limits
================

At each source temperature a machine runs between a smallest duty and a
largest one. A request below the smallest leaves it off. A request above the
largest is reduced to a duty that runs, and the result names the limit that
held it there; if no such duty is found, it leaves the machine off as well.

.. chart:: operating-map
   :data: operating-map
   :name: operating-map-chart
   :alt: The duties the default ASHPB runs at against a 50 °C tank, over the outdoor temperature. The largest duty rises from 4.7 kW at −25 °C to 22.9 kW at 5 °C and there steps to 29.4 kW, where frost ends, and passes 40 kW near 20 °C; the smallest rises from 1.1 to 8.4 kW. The COP grows with the outdoor temperature. Switches show the other four machines and other tank or room conditions.

   Steady results of the default machines. The line is the largest duty, with
   the limit that holds it; select its name for the way past it. The step at
   5 °C outdoors is the frost correction, which ends there. The dotted line is
   the nameplate duty.

.. _capacity-binding:

Reading ``capacity_binding``
----------------------------

A running result with ``capacity_clamped == "max"`` delivered less than it was
asked for: ``Q_max [W]`` is the duty delivered and ``Q_request [W]`` the duty
requested. ``capacity_binding`` names the limit that held the delivered duty
down. An ASHP asked for its largest duty, or up to 0.1 % less, can carry the
same mark and deliver all it was asked for (:ref:`ashp-part-load`);
``Q_unmet [W]`` is then zero.

The reduced duty is found by a search, which need not reach the largest duty
that runs. Against a 65 °C tank at 5 °C outdoors the default ASHPB meets a
request of 17 kW in full, and one of 20 kW is reduced to 15.1 kW. The search
can also find none: at −17 °C a request of 30 kW is reduced to 4.1 kW, and one
of 60 kW leaves the machine off with ``failure_reason == "pr_above_max"``.

.. list-table::
    :class: stack-narrow
    :header-rows: 1
    :widths: 28 34 38

    * - ``capacity_binding``
      - The limit it reached
      - What to change
    * - .. _binding-compressor:

        ``"compressor"``
      - The compressor runs at its speed ceiling ``rps_max``. A request met
        at that speed without any reduction reports the same value.
      - Size the machine for the load with ``hp_capacity``, reduce the
        request, or pass ``rps_max`` for a compressor that turns faster.
    * - .. _binding-condensing-temperature:

        ``"condensing_temperature"``
      - The condensing temperature reached ``T_cond_max``, the top of the
        compressor envelope.
      - Lower the temperature the heat is delivered at (the tank set points of
        a boiler). Use a refrigerant with a higher limit (R290, R134a), or
        pass ``T_cond_max`` for a compressor with another limit.
    * - .. _binding-discharge-temperature:

        ``"discharge_temperature"``
      - The compressor discharge temperature reached ``T_dis_max``. By default
        the suction stays dry, and :ref:`nothing but a smaller duty
        <discharge-control-stages>` holds the limit.
      - Reduce the temperature lift: a lower tank or supply temperature, or a
        warmer source. Use a refrigerant that discharges cooler (R290,
        R134a), or pass ``T_dis_max`` for a compressor with another limit.
        ``x_suction_min`` below 1 describes a compressor that :ref:`cools its
        suction <suction-cooling-option>` to hold the limit.
    * - .. _binding-pressure-ratio:

        ``"pressure_ratio"``
      - The compressor pressure ratio reached ``PR_cycle_max``, the
        single-stage limit.
      - Reduce the temperature lift, or pass ``PR_cycle_max`` for a
        compressor with another limit.
    * - .. _binding-source-fluid-freezing:

        ``"source_fluid_freezing"``
      - The source-loop liquid reached its operating limit, its freezing
        point plus 3 K.
      - Use an antifreeze mixture, or a stronger one
        (``source_fluid="MEG-30%"``), or take less heat from the source.
    * - .. _binding-outdoor-coil:

        ``"outdoor_coil"``
      - The outdoor coil of the ASHPB (air-to-water) cannot absorb the
        evaporator duty at the fan's largest airflow.
      - Reduce the request, or give the outdoor coil and fan of the actual
        unit (``LMTD_ou_rated``, ``dV_fan_a_max``).
    * - .. _binding-source-heat-exchanger:

        ``"source_heat_exchanger"``
      - The source heat exchanger cannot absorb the evaporator duty at the
        approach temperatures the search admits.
      - Reduce the request, raise the source temperature or flow, or enlarge
        the source heat exchanger.
    * - .. _binding-cycle:

        ``"cycle"``
      - A coil is at its largest airflow and at the widest approach
        temperature the search admits (``dT_approach_bounds``).
      - Reduce the request, or size the machine for it with ``hp_capacity``,
        which scales the coils and the compressor. Widen
        ``dT_approach_bounds`` if the coil is meant to run a larger approach.

A result that was not reduced carries ``None`` (an empty cell in a data
frame), except at the speed ceiling. A unit that did not run at all reports a
``failure_reason`` instead (:doc:`/results/failure-reasons`).

An off row at the speed floor (``failure_reason == "compressor_min_speed"``)
carries ``capacity_clamped == "min"``: the least duty the unit delivers is
more than the request, and ``Q_min [W]`` is that least duty. Its
``capacity_binding`` is ``"compressor"``, the compressor at ``rps_min``.

.. dropdown:: Comparing the two duties: signs, and a room's sensible heat

    ``Q_max [W]`` is a magnitude, while ``Q_request [W]`` keeps the sign of the
    request, negative for heating in ``AirSourceHeatPump`` and
    ``GroundSourceHeatPump``, so compare ``Q_max [W]`` with
    ``abs(Q_request [W])``. One case differs: an ``AirSourceHeatPump`` asked
    with ``request_basis="sensible"`` takes ``Q_request [W]`` as the room's net
    sensible heat, while ``Q_max [W]`` stays the refrigerant-side heat of the
    indoor coil. Compare ``abs(Q_request [W])`` with ``Q_room_sensible [W]``,
    the net sensible heat the room gave up or received; ``Q_unmet [W]`` is the
    shortfall on that basis.

Compressor operating envelope
-----------------------------

The five families share one envelope, defined in
:mod:`tmhp.compressor_envelope`. A result reported as running
(``hp_is_on``, ``converged``, ``failure_reason == "none"``) satisfies all
of it. Every input is a constructor argument, and a value you give replaces
the default.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 18 36 46

    * - Input
      - Default
      - What it limits
    * - ``rps_max``
      - ``None``: ``max(120, 1.5 × rps_rated)``.
      - The speed ceiling. Every default machine has 120 rev/s.
    * - ``rps_min``
      - 15 rev/s
      - The speed floor: a request below the least duty the compressor
        delivers there leaves the unit off (:ref:`compressor_min_speed
        <compressor-min-speed>`).
    * - ``PR_cycle_max``
      - 11 for every family.
      - The pressure ratio of a single-stage scroll. It binds at high lift
        inside the discharge limit: the default 15 kW ASHPB with R290, asked
        for 15 kW at −20 °C outdoor against a 60 °C tank, is held at 3.19 kW by
        it.
    * - ``T_cond_max``
      - ``"auto"``: by refrigerant (:ref:`next section
        <condensing-limit>`). ``None`` switches the check off.
      - The highest condensing pressure, stated as its saturation temperature.
    * - ``T_dis_max``
      - ``"auto"``: 150 °C for R32, 135 °C for every other refrigerant.
        ``None`` switches the check off.
      - The temperature of the gas leaving the compressor.
    * - ``x_suction_min``
      - 1.0 for every refrigerant: the suction stays dry. ``None`` and
        ``"auto"`` read as 1.0.
      - The lowest vapour quality the suction may have. A number in (0, 1)
        switches the :ref:`discharge-temperature control
        <discharge-control-stages>` on: a point above ``T_dis_max`` is held at
        it by a smaller superheat and then a wet suction. No value has an
        established basis, and compressor reliability is not evaluated.

.. dropdown:: Where the speed and discharge limits come from

    **Speed ceiling.** The rated speed is solved first over ``[rps_min, 150]``.
    120 rev/s is the top of variable-speed scroll and rotary ranges and a
    property of the compressor, not of the nameplate
    (:func:`tmhp.compressor_envelope.default_rps_max`); the scored catalogues
    run at up to 2.19 × their rated speed (WH-WXG09ME8 at −15 °C outdoor and
    65 °C leaving water, 76.1 rev/s). A machine rated above 80 rev/s keeps
    1.5 × its rated speed, the catalogue maximum-to-rated capacity ratio. No
    default machine is rated that high: the fastest is the GSHPB, rated at
    B0/W55 at 67.0 rev/s with its default R290 and 71.0 rev/s with R134a, so
    every default machine has ``rps_max`` = 120 rev/s.

    **Discharge temperature.** The defaults are compressor protection settings
    (``DISCHARGE_TEMP_MAX_C``): Danfoss SH (R410A) discharge gas ≤ 135 °C;
    Danfoss PSH (R410A/R454B) wet injection from 121 °C, safety maximum 135 °C;
    Danfoss DSF (R32) external discharge-gas protection opening at ≤ 150 °C.
    Only the R410A and R32 values rest on a protection value published for the
    fluid; the others are assumed. Unit controllers act earlier on the
    discharge *pipe* (Daikin room units: frequency drop from about 100 °C, stop
    at 110–120 °C). The model uses the protection value: its discharge
    temperature is that of the gas leaving the compressor, from the energy
    balance with the map's shell heat loss ``Q_cmp_loss = f_loss E_cmp``
    (:doc:`/concepts/shared/compressor`), not the pipe temperature a unit
    controller reads.

    **Pressure ratio.** Ratios above 11 belong to two-stage or injection
    machines, which the single-stage cycle does not describe.

The airflow limits of the fans are on :doc:`/concepts/shared/fans`, those of the
ground loop in the :ref:`loop-flow inputs <loop-flow-inputs>` of
:doc:`/concepts/shared/ground-flow`.

.. _indoor-approach-search-domain:

.. dropdown:: Search range of the indoor approach temperature (GSHP)

    ``indoor_approach_min_K`` and ``indoor_approach_max_K`` bound the approach
    temperatures the cycle search tries, 1–25 K by default. They are numerical
    search limits, not limits of the airflow or the water flow.

    A wide water-flow interval can require an indoor approach above 20 K: the
    exchanger has to close while the compressor stays above its lowest pressure
    ratio. Cooling a room at 26 °C to 25 K puts the lowest evaporating
    temperature at 1 °C. With a custom fan curve such a case has a feasible
    point at a part load of 0.3 and 36 L/min. With the generic fan's smallest
    airflow of 15 % it has no steady solution there: the pressure-ratio floor
    and the duties of both exchangers cannot be satisfied together, and the
    requested point is infeasible.

.. _condensing-limit:

Condensing limit (``T_cond_max``)
---------------------------------

Every published compressor envelope ends at a maximum condensing temperature,
which is a maximum high-side pressure: the shell, the scroll set and the motor
are built for it, and the unit's high-pressure switch stops the compressor just
above it. The default follows the refrigerant. It decides how hot a boiler can
make its tank, because the cycle condenses above the tank temperature.

.. chart:: range-chart
   :data: condensing-limits
   :name: condensing-limits-chart
   :alt: The default condensing limit of nine refrigerants, from 65 °C for R407C, R410A and R32 to 100 °C for R600a, and the tank cut-out of a default boiler, 7 K below it for a pure refrigerant. The cut-outs of R407C, R410A, R32 and R717 lie below the 65 °C upper set point; those of R290, R1234yf, R134a, R1234ze(E) and R600a lie above it.

   The default ``T_cond_max`` of each refrigerant and the tank temperature at
   which the nameplate duty condenses on it. A boiler whose dot lies left of
   the upper set point heats the tank past the dot at a reduced duty, or stops
   there with ``condensing_limit_control="stop"``.

Any other refrigerant gets the dew point at 0.9 of its critical pressure. A
machine whose **rating point** condenses above the limit is refused at
construction (``ReferenceStateError`` naming the standard, the condensing
temperature and ``T_cond_max``): the nameplate cannot be defined outside the
envelope.

.. dropdown:: Basis of each default limit

    .. list-table::
        :class: stack-narrow stack-term
        :header-rows: 1
        :widths: 16 84

        * - Refrigerant
          - Basis (upper end of the high-side working range of compressors sold for the fluid)
        * - R410A
          - Copeland ZP*K3E/K5E application envelope tops at about 65.5 °C
            (replacement guidelines C050202, fig. 2); Danfoss PSH019–039 "65 °C
            saturated condensing temperature"; Danfoss DSH working range to
            41.7 bar(g) = 64.9 °C (extended models 68 °C).
        * - R32
          - Danfoss DSF090 working range high side to 43 bar(g) = 65.2 °C;
            Copeland YP (R32) is stated to cover the field of application of
            the R410A scrolls.
        * - R407C
          - Danfoss HHP heat-pump scrolls: working range high side to
            27.4 bar(g) = 65.0 °C dew point (Copeland ZR envelope: about 67 °C).
        * - R290
          - Copeland ZH04KCU–ZH16KCU heat-pump scrolls: high-side PS 28 bar(g)
            = 76.0 °C (Danfoss VZN: working range to 31.5 bar(g) = 82 °C).
        * - R134a
          - Danfoss VZN with R513A, the R134a pressure class: working range high
            side to 25.9 bar(g), 81.0 °C as R134a.
        * - R1234yf
          - No envelope published for this fluid was found; the R134a pressure
            class would allow 83.3 °C. 75 °C is about 20 K below the critical
            point, as for R290.
        * - R1234ze(E)
          - Danfoss PSG605–800: working range to 25.3 bar(g) = 93.0 °C.
        * - R600a
          - Danfoss PSG605–800: working range to 19.6 bar(g) = 102.0 °C.
        * - R717
          - The 40 bar class of ammonia heat-pump compressors (GEA Grasso V HP,
            39 bar, hot water about 70 °C); 50 and 63 bar machines reach
            82–95 °C.
        * - any other
          - No published envelope reaches it, and next to the critical point the
            condenser has almost no latent heat left. R744 gets 26.4 °C: its
            heat pumps are transcritical, which the subcritical cycle does not
            describe.

.. dropdown:: How the limit is checked, and what each family does at it

    The check compares pressures: a running state is outside when its condensing
    pressure exceeds the dew pressure at ``T_cond_max`` (by more than the
    pressure of ``CONDENSING_TOL_K`` = 0.01 K). For a zeotropic blend the
    envelope temperature is the dew point while the cycle's own condensing
    temperature is the bubble point, lower by the glide: R407C reaches the 65 °C
    limit when ``T_ref_cond_sat_l`` is 61.2 °C. It is judged before the discharge
    temperature, since it does not depend on the efficiency model.

    The condensing temperature is the demand-side temperature plus the condenser
    approach, and the approach shrinks with the duty, so a smaller duty cures
    the limit:

    * **ASHP, GSHP.** A candidate above the limit is rejected inside the
      operating-point search. When that leaves a capacity ceiling the family
      cannot name (``"cycle"``), the same request is solved once more without
      the limit; a ceiling that then rises is reported with
      ``capacity_binding == "condensing_temperature"``. With no deliverable duty
      the result is the off state with
      ``failure_reason == "condensing_temp_above_max"``.
    * **ASHPB, GSHPB, WSHPB.** The solved operating point is checked;
      ``analyze_steady`` and each dynamic step then run at the duty that
      condenses on the limit, with ``capacity_clamped == "max"`` and
      ``capacity_binding == "condensing_temperature"``. The refused request and
      the lowest duty of the ladder give two points of the condensing
      temperature over the duty, the secant gives the duty on the limit, and one
      solve confirms it (exactly, for a mixed tank whose approach is ``Q / UA``;
      a stratified tank's coil-side water warms with the duty, and the secant is
      repeated). When the tank itself is at the limit no duty runs: the off
      state with ``failure_reason == "condensing_temp_above_max"``.

    An 8 kW R410A boiler with a 500 W/K tank coil and no circulating water (16 K
    approach, 71 °C at W55) is refused at construction.

The thermostat band at the cut-out
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The *cut-out* is the tank temperature at which the nameplate duty condenses on
the limit: ``T_cond_max`` (as the cycle's bubble point) less
``hp_capacity / K_tank_hx`` (``K_tank_hx``: the heat the tank heat exchanger
carries per kelvin of condensing temperature above the tank water). With the
default tank heat exchanger it is 57.9 °C for R410A, 58.0 °C for R32 and
68.0 °C for R290, the same at every capacity and in all three boiler families.
``condensing_limit_control`` says what a dynamic run does there: charge on at a
reduced duty (``"reduce_duty"``, the default; next section) or end the charge
(``"stop"``). Either way the run ends inside the step, at the tank temperature
where the charge ends.

With an upper set point above that temperature the call would still stand there,
and the compressor would hold the tank against its losses instead of ending the
call and letting the tank cool to the lower set point. The constructor therefore
caps the thermostat band:

* with ``"reduce_duty"`` at the tank temperature at which the smallest duty the
  compressor runs at condenses on the limit, evaluated at the rating point's
  source (:func:`tmhp.compressor_envelope.limit_tank_setpoints_to_charge_limit`;
  the ASHPB's 60–65 °C becomes 60–63.2 °C with R410A), or at the cut-out where
  another limit withholds the reduced duty at that source (such as the freezing
  limit of the WSHPB's water loop with ``Ts`` at 5 °C or colder);
* with ``"stop"`` at the cut-out
  (:func:`tmhp.compressor_envelope.limit_tank_setpoints_to_envelope`; the
  ASHPB's 60–65 °C becomes 52.9–57.9 °C with R410A);
* a ``T_tank_w_lower_bound`` that is not below the cap is moved down to keep the
  width of the band;
* an ``OperatingLimitWarning`` says what was changed, and
  ``T_tank_w_setpoints_requested`` keeps the values asked for.

A set point inside the envelope is untouched and nothing warns -- 65 °C with
R290 or R134a, which is why ASHPB, GSHPB and WSHPB default to R290.

The row says what stopped the compressor in its step: ``hp_stop_reason ==
"condensing_limit"`` where the end of the charge stopped it while the thermostat
would still have run it (its call stands, or a minimum run time has not passed),
``None`` where the thermostat ended the run itself, as at an upper set point
capped at the cut-out.

.. dropdown:: With "stop": a charge that ends on the cut-out, and one that is held there

    The machine runs at its nameplate duty up to the cut-out: the 8 kW R410A
    ASHPB with its default 151 L tank, one hour from 50 °C at 10 °C outdoor
    without a draw, delivers 1.40 kWh of heat and stops at 57.9 °C with 60 s and
    with 600 s steps alike. Its upper set point is the capped one, so the
    thermostat ends those runs and no row has a ``hp_stop_reason``.

    With its upper set point moved to 65 °C after construction the same boiler
    holds the tank at 57.9 °C, running for a small part of each step, and every
    row from the one in which it gets there has
    ``hp_stop_reason == "condensing_limit"``, with 60 s and with 600 s steps.

Charging past the cut-out at reduced duty
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

At the cut-out an inverter unit lowers its frequency and keeps charging at a
smaller duty; a fixed-speed unit stops. ASHPB, WSHPB and GSHPB with the mixed
tank model the first by default. The stratified and hybrid tanks of GSHPB take
only ``"stop"``. A dynamic run charges on past the cut-out at a duty that falls
along a straight line in the tank temperature
(:doc:`/concepts/shared/condensing-limit-charging` derives that line and says
where it applies). At the rating point's outdoor air the 15 kW R32 ASHPB charges
its tank to 62.9 °C, against 58.0 °C with ``"stop"``.

.. _discharge-control-stages:

Discharge-temperature control
-----------------------------

By default the suction gas stays dry, and nothing but the duty is lowered to hold
``T_dis_max``. The limit is reached at the set superheat ``dT_superheat``, 5 K
(:ref:`fixed-superheat`). A point above it runs at a smaller duty, or the unit is off
with ``failure_reason == "discharge_temp_above_max"``.

With ``x_suction_min`` below 1 the model cools the suction first, as some units
do: it takes away superheat, then lets the suction go wet down to that quality,
and only then lowers the duty. ``discharge_control`` is true in the rows where it
did, and ``dT_ref_superheat [K]`` and ``quality_ref_cmp_in [-]`` say how far.
Liquid and vapour injection are not modelled.

:doc:`/concepts/shared/discharge-limit` shows both cases over the tank
temperature, says what the option does not evaluate, and counts the catalogue
points that the limit holds back with the defaults.

A dynamic step solves its cycle once, at one tank temperature, so the limit is not
followed inside the step, and a long step can heat a tank past the temperature at
which the limit refuses every duty. Charged for one hour from 40 °C at −10 °C
outdoor, the default 15 kW R32 boiler reaches 58.0 °C in one 3600 s step and
52.8 °C in 60 s steps.

Efficiency outside the map data
-------------------------------

Steady results of every family, and the dynamic results of ASHP, carry
``efficiency_extrapolated`` (bool): the point lies outside the data of the
default efficiency maps (30–110 rev/s and the hull in pressure ratio and
evaporating temperature). The factors of ``compressor_scale`` do not change
where that is.

The default maps are followed outside their data as they are. They stay inside
their ranges at every speed and pressure ratio the models search, so at low
speed the envelope ends at the speed floor ``rps_min`` or at the
discharge-temperature limit. Where a factor of ``compressor_scale`` takes a
quantity out of its range, the point is infeasible. No failure reason or
binding names the efficiency.

The words ``rated`` and ``ref`` in the names of the inputs follow the
:doc:`naming rules </contributing/naming>`.
