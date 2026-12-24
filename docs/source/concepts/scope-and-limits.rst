================
Scope and limits
================

TMHP aims at a useful accuracy from a nameplate (:doc:`/getting-started/minimal-input`),
not at reproducing one machine from its drawings. That bargain has a price:
some things are outside the models and are refused, and others are computed
with a simplification. This page lists both, and for each one says how it
shows in a result — the key to look at, the warning raised — so that a number
is not trusted further than the model behind it.

The limits of the compressor envelope and the meaning of every
``failure_reason`` have their own pages
(:doc:`/results/operating-limits`, :doc:`/results/failure-reasons`);
they are linked here, not repeated.

What a running result claims
============================

A row with ``hp_is_on == True``, ``converged == True`` and
``failure_reason == "none"`` is a closed single-stage vapour-compression
cycle: the energy balance holds, heat flows from warm to cold in every heat
exchanger, and the compressor is inside its envelope. It does *not* claim
that the request was met (``capacity_clamped``, ``Q_unmet [W]``), that the
compressor ran the whole step in a boiler simulation (``runtime_fraction [-]``), or that the
compressor efficiency was read inside its data (``efficiency_extrapolated``).
:doc:`/results/result-keys` describes these keys.

.. _refused-outside-models:

Refused: outside the models
===========================

Nothing in this table is returned as if it had been met. The request fails
at construction with an error, returns the off state with a reason, or —
where a smaller duty stays inside the limit — runs at that duty with the limit
named in ``capacity_binding``.

.. list-table::
    :header-rows: 1
    :widths: 28 36 36

    * - Not modelled
      - What happens
      - Read more
    * - Transcritical cycles (R744 at heating temperatures)
      - Construction fails. A water heater: ``ValueError``, the critical
        temperature is not above the delivery set point. The other families:
        ``ReferenceStateError`` (``reference_capacity_inconsistent``), naming
        the condensing temperature and the critical temperature
      - :doc:`refrigerant-and-coolprop`
    * - User-defined ``HEOS::`` mixtures
      - Not supported. With the reference state left to be solved
        (``rps_rated`` and ``m_dot_ref_rated`` omitted), construction
        fails. With the default compressor
        displacement every family raises CoolProp's ``ValueError`` while
        it sizes the compressor at the rating point, whatever
        ``T_cond_max`` is: "Unable to use input parameter [Tcrit] …" for
        ``HEOS::R32[0.7]&R1234yf[0.3]``, "phase envelope must be built …"
        for ``HEOS::R32[0.5]&R125[0.5]``. With ``V_cmp_ref`` given, the
        first fails the same way and the second raises TMHP's
        ``ValueError`` (no default ``T_cond_max`` for a mixture); with
        ``T_cond_max=None`` as well, ``AirSourceHeatPump`` raises
        ``ReferenceStateError`` and ``AirSourceHeatPumpBoiler`` runs for
        more than a minute without returning. With ``V_cmp_ref``,
        ``T_cond_max=None``, ``rps_rated`` and ``m_dot_ref_rated`` all
        given, the second mixture builds, and the points tried are off with
        ``failure_reason == "cycle_invalid"``
      - :doc:`refrigerant-and-coolprop`
    * - Two-stage compression, vapour or liquid injection, economisers
      - The cycle is single-stage. Where a real unit would need them the
        point is outside the envelope (``failure_reason`` is
        ``"pr_above_max"`` or ``"discharge_temp_above_max"``), the duty is
        reduced (``capacity_binding``), or the point runs and reports the
        single-stage COP: the injection machines of the validation set run
        up to 16 % below their catalogues at A−7/W55 and A−7/W65, the 9 and
        12 kW units below and the 16 kW one up to 1.0 % above
        (:ref:`high-lift-deficit`)
      - :doc:`/results/operating-limits`
    * - Operation beyond the compressor envelope
      - Condensing above ``T_cond_max``, discharge above ``T_dis_max`` or a
        pressure ratio above 11: reduced duty, the off state below the smallest
        duty inside the envelope (a request refused only at low speed,
        ``compressor_min_speed``), or the off state with the limit's reason --
        never a running row outside it
      - :doc:`/results/failure-reasons`
    * - A source loop colder than its liquid allows
      - The loop liquid is never colder than its freezing point plus 3 K
        (25 % ethylene glycol in GSHP and GSHPB: −8.0 °C; water in WSHPB:
        3 °C). A heating duty that would chill it further is reduced
        (``capacity_binding == "source_fluid_freezing"``); when none fits the
        unit is off with ``failure_reason == "source_fluid_freezing"``
      - :ref:`source-fluid`
    * - A machine that cannot exist
      - A nameplate the default compressor cannot deliver at the rating
        point, or one whose rating point is outside the envelope, is refused
        at construction (``ReferenceStateError``)
      - :doc:`/concepts/shared/compressor`
    * - Inputs outside their physical range
      - ``ValueError`` before anything is computed (NaN, a negative capacity
        or flow, a kelvin value where °C is expected, a schedule of the wrong
        length)
      - :doc:`/results/failure-reasons`
    * - Water-source space conditioning
      - Not available: there is no class for it
      - :doc:`/models/index`

Simplified: computed, but approximately
=======================================

These are inside the models and return normal results. The third column says
which way the simplification leans and where it can be seen.

The refrigerant cycle
---------------------

.. list-table::
    :header-rows: 1
    :widths: 28 36 36

    * - Simplification
      - What it means
      - How it shows
    * - One compressor's efficiencies for every machine
      - The volumetric efficiency, the overall efficiency and the heat-loss
        share come from three maps of one 46 cm³/rev R290 scroll (134
        measured points), in
        the pressure ratio, the speed and the evaporating temperature, the
        same for every refrigerant and every compressor. The electrical input
        is that of the inverter input; there is no separate drive model.
        Applied without calibration the defaults run low against the
        air-to-air catalogues (COP bias −11.5 %) and come close to the
        air-to-water ones on average (+1.3 %: low where the coil frosts, high
        in warm, humid air).
        A model can only scale these maps (``compressor_scale``), not replace
        them. Outside the data the maps are extrapolated, not clamped at its
        edge
      - ``efficiency_extrapolated == True`` outside the data (30–110 rev/s
        and the measured hull in pressure ratio and evaporating
        temperature), often at ordinary points: every speed below 30 rev/s
        and every speed above 110 rev/s. Every family is rated inside the
        data with each of R32, R410A, R290, R134a, R1234yf and R600a.
        :doc:`/validation/compressor-maps`
    * - Compressor losses as on one compressor
      - The share of the electrical input that leaves the shell as heat
        instead of reaching the gas (``f_loss``) is that of the measured R290
        scroll at the same pressure ratio and speed, and it is not tied to the
        overall efficiency: a scale that changes one leaves the other
      - Not flagged. ``T_ref_cmp_out [°C]`` follows the discharge
        temperatures of that compressor, not those of the machine modelled
    * - Discharge temperature held by the duty alone
      - By default the suction stays dry at the set superheat, and a point
        whose discharge is above ``T_dis_max`` runs at a smaller duty or is
        off. ``x_suction_min`` below 1 adds a smaller superheat and a wet
        suction (:ref:`suction-cooling-option`), on maps fitted to dry
        suction and without evaluating whether the compressor tolerates it.
        Liquid and vapour injection are not modelled
      - The limit binds on 17 of the 153 air-to-water catalogue points of the
        scored units, all R32: 6 are delivered short and 11 are off. None of
        them is scored (:ref:`the limit against the catalogues
        <discharge-limit-against-catalogues>`). Rows the option acted on have
        ``discharge_control == True``
    * - No pressure drop
      - Heat exchangers and lines are isobaric and the expansion is
        isenthalpic
      - Not flagged. ``P_ref_cmp_out [Pa]`` equals the condensing pressure in
        every row
    * - Superheat and subcooling as set values
      - The suction superheat is ``dT_superheat`` at every operating point:
        an expansion valve that always holds its set point. The subcooling is
        ``dT_subcool``, or what the condenser approach admits; the refrigerant
        charge that sets it in a unit is not modelled (:ref:`fixed-superheat`)
      - Not flagged. ``dT_ref_superheat [K]`` is the superheat the cycle ran
        at; the subcooling is ``T_ref_cond_sat_l [°C]`` less
        ``T_ref_exp_in [°C]``
    * - One conductance per heat exchanger
      - Each coil is a single ε-NTU exchanger against the refrigerant's
        saturation temperature, with a ``UA`` that follows the flow.
        Desuperheating and subcooling zones, fin geometry and refrigerant
        distribution are not resolved
      - Not flagged. The default ``UA`` rules and their spread are in
        :doc:`/validation/defaults`
    * - Quasi-steady cycle in time
      - A dynamic step solves a steady cycle; refrigerant migration and the
        warm-up after a start are not simulated. Thermal mass is in the tank
        water and the borehole only
      - Starts cost nothing in a dynamic boiler run (``hp_starts [-]`` counts
        them). No on/off cycling is modelled: a request no operating point
        delivers is the unit off, the whole request unmet
        (``compressor_min_speed`` below the minimum speed;
        :mod:`tmhp.min_capacity`)
    * - No standby power
      - An off row draws nothing: crankcase heater, controls and an idling
        pump are not modelled
      - ``E_tot [W]`` is 0 on off rows; add a standby load yourself for an
        annual balance

Air side
--------

.. list-table::
    :header-rows: 1
    :widths: 28 36 36

    * - Simplification
      - What it means
      - How it shows
    * - Dry air at one standard atmosphere
      - Every air coil takes the density of the air it draws in — outdoor air
        at ``T0``, room air at ``T_a_room`` — as dry ideal-gas air at
        101 325 Pa (:func:`tmhp.air_properties.air_density`): both coils of
        ASHP (air-to-air), the outdoor coil of ASHPB (air-to-water) and the
        GSHP indoor coil, also in the empirical GSHP. The specific
        heat is constant (1005 J/(kg K)); humidity and altitude are left out,
        and fan power does not follow the density
      - Not flagged. ``dV_ou_a [m3/s]`` and ``dV_iu_a [m3/s]`` are volumes at
        the coil inlet; at 1 600 m the real density is 18 % lower
        (:ref:`ashp-air-density`)
    * - Dehumidification only on request (ASHP), never in GSHP
      - Without a room humidity the indoor coil is dry: all of the cooling
        duty is sensible and no moisture is removed. With ``RH_room``
        (``RH_room_schedule`` in a dynamic run) the ASHP coil condenses water
        below the room's dew point: an apparatus-dew-point / bypass-factor
        coil whose surface is at the evaporating temperature, with the dry
        coil's ``UA``, Lewis number 1 and condensate leaving at the coil
        temperature (:ref:`ashp-wet-coil`). Not modelled: wet-surface
        enhancement, re-evaporation while the compressor cycles, frost on the
        indoor coil, heating humidification, and in GSHP a request stated as
        the room's sensible load (ASHP takes one with
        ``request_basis="sensible"``).
        The default indoor ``UA`` was not derived for a wet coil, and the
        model's sensible heat ratio lies above the catalogues'
        (:doc:`/validation/ashp-parity`, *Cooling and latent load*). The GSHP
        indoor coil is always dry
      - ``Q_iu_sensible [W]``, ``Q_iu_latent [W]``, ``SHR_iu [-]`` and
        ``m_dot_iu_condensate [kg/s]`` on every ASHP row (latent 0, ratio 1
        for a dry coil); ``RH_room [-]`` is NaN where no humidity was used.
        A dry coil's ``Q_ref_iu [W]`` is all sensible: at a low sensible heat
        ratio that is not a catalogue's *total* capacity. The exergy columns
        of the indoor air are the thermal exergy of a dry air stream; no
        moist-air exergy balance is modelled, so on a row whose coil removes
        water ``Xc_iu_hx [W]``, ``X_eff_iu_hx [-]`` and ``X_eff_sys [-]``
        are NaN
    * - Fans at the flow of least power
      - Each operating point is the one of least total electrical input the
        fan limits allow, to the tolerance of the search: it sets both air
        flows of an ``AirSourceHeatPump`` and the outdoor air flow of an
        ``AirSourceHeatPumpBoiler``. A unit follows its own controller and
        the fan step its user selects, so this is the favourable end of what
        the fans leave open, not a prediction of a controller. At the four
        points of :ref:`ashp-fan-control` the default 4 kW air-to-air unit
        runs its indoor fan at its largest flow (in heating at 2 kW, to the
        tolerance of the search); with the indoor flow held at half of that,
        the COP is 13 to 16 % lower at half load and 25 to 33 % lower at
        nameplate load, which the unit then falls 1 to 3 % short of
      - Not flagged. ``dV_iu_a [m3/s]`` and ``dV_ou_a [m3/s]`` are the flows
        the search chose. Equal limits hold a fan at one flow:
        ``dV_iu_fan_a_min`` / ``dV_iu_fan_a_max`` and ``dV_ou_fan_a_min`` /
        ``dV_ou_fan_a_max`` (ASHP), ``dV_fan_a_min`` / ``dV_fan_a_max``
        (ASHPB)
    * - Frost as a correlation (ASHP, ASHPB)
      - At and below 5 °C outdoor the EnergyPlus frost multipliers are
        applied to a frost-free cycle, evaluated at the evaporating
        temperature of each candidate operating point. EnergyPlus uses the
        constants with its coil-temperature correlation, and what they were
        fitted to is not known. They are not refitted, so at the evaporating
        temperature -- colder than the fin surface -- they are an
        extrapolation; a defrost is in the mean, not
        resolved in time. As in EnergyPlus the fixed losses apply in any air
        below 5 °C, also air too dry to frost the coil (an optional
        frost-point band removes them). EnergyPlus applies the multipliers
        to air-to-air DX coils; the boiler takes them unchanged, with the defrost
        heat drawn from the tank water
      - ``defrost_fraction [-]``, ``frost_capacity_factor [-]``,
        ``E_defrost [W]``, ``T_frost_coil [°C]``; ``Q_ref_iu_frost_free [W]`` (ASHP) or
        ``Q_ref_tank_frost_free [W]`` (ASHPB) is the cycle that was solved
        (:ref:`ASHP <ashp-frost>`, :ref:`ASHPB <ashpb-frost>`)

Ground and source water
-----------------------

.. list-table::
    :header-rows: 1
    :widths: 28 36 36

    * - Simplification
      - What it means
      - How it shows
    * - Loop liquid with constant properties
      - The properties of ``source_fluid`` are those of the mixture at 0 °C
        (water: 1000 kg/m³, 4186 J/(kg K)) and do not change with temperature
        during a run. ``UA_ground`` is not derated for an antifreeze's poorer
        film coefficient
      - Not flagged. ``T_bhe_f_in [°C]`` is the loop temperature the freezing
        limit acts on
    * - Parts of the ground model that still assume water
      - The hydraulic pump model, the flow-dependent borehole resistance,
        the coupled ground-flow solver and the dynamic borehole response use
        the properties of water also for the default glycol
      - Pump power of the hydraulic model is understated for a glycol loop,
        and loop temperatures differ by about 0.1 K; a model whose
        ``source_fluid`` you chose says so in a ``UserWarning``
        (:ref:`source-fluid`)
    * - Ground as a line-source response
      - Homogeneous ground at a constant undisturbed temperature, boreholes
        through a g-function and a borehole resistance; no seasonal surface
        wave, no gradient, no groundwater flow
      - ``T_bhe [°C]``; the limits of the dynamic borehole are listed in
        :doc:`/concepts/shared/ground-response`, *Limits*
    * - ``analyze_steady`` has no ground history
      - A steady ground-source point is solved against the temperature you
        give (``T_source``, ``T_bhe_wall``, or the undisturbed ``Ts``); the
        ground does not respond
      - ``T_bhe [°C]`` of a steady row without ``T_bhe_wall`` is
        back-calculated from the load and can lie above ``Ts`` while heat is
        extracted. Use ``analyze_dynamic`` for the ground response
    * - Source water as a temperature (WSHPB)
      - The source is a prescribed water temperature around a submerged
        coil; the water body itself is not modelled
      - In ``analyze_dynamic``, ``Ts [°C]`` repeats the step's
        ``T_source_w_schedule`` value. In ``analyze_steady``, ``T_source``
        is the loop fluid leaving the source-water coil and appears as
        ``T_bhe_f_out [°C]``; ``Ts [°C]`` there is the constructor's ``Ts``
        (default 16 °C), not the input (:doc:`/concepts/models/wshpb`)

Demand side
-----------

.. list-table::
    :header-rows: 1
    :widths: 28 36 36

    * - Simplification
      - What it means
      - How it shows
    * - No building model
      - ASHP and GSHP take the load and the room temperature as inputs. A
        load that is not met does not cool the room
      - ``Q_unmet [W]`` reports the shortfall; feeding it back is the
        caller's job (:doc:`/integrations/index`)
    * - Fully mixed tank by default
      - The boilers' tank is one node; only GSHPB offers a multi-node tank
        (``tank_model``). Tank properties are those of water at constant
        density and specific heat
      - ``T_tank_w [°C]`` is the single tank temperature
        (:ref:`GSHPB tank backends <gshpb-tank-backends>`)
    * - Hot water that is not delivered
      - A draw the tank cannot serve at the set point is not an error
      - ``Q_dhw_unmet [W]`` per step and one ``DHWUnmetWarning`` per run
        (:ref:`hot-water-service`)
    * - A compressor that cannot run
      - A point outside the operating range of the machine -- a discharge
        temperature, condensing pressure or pressure ratio above the limit,
        a source liquid that would freeze -- is the off state or a reduced
        duty, not an error
      - ``failure_reason`` / ``capacity_binding`` on the row and one
        ``OperatingLimitWarning`` per steady call or dynamic run
        (:ref:`operating-limit-warning`); ``operating_range()`` for the
        standard test conditions (:ref:`operating-range`)
    * - Time step and thermostat
      - The thermostat switches inside a step, but one cycle is solved per
        step
      - ``runtime_fraction [-]``; step-size guidance in
        :ref:`time-step-and-thermostat`

What has been compared with data
================================

The air-source families are compared with manufacturer catalogues, with no
parameter fitted to them; the ground- and water-source families share the
same cycle core but have not been compared with unit data. The numbers, the
units shown but not scored and the reasons are in :doc:`/validation/index`.

.. _high-lift-deficit:

High lift: hot water in cold weather
------------------------------------

The acceptance gate for high lift
(``validation/gate/high_lift_gate.yaml``; ``uv run python -m
validation.gate.evaluate`` prints where it stands) is the catalogue COP within
10 % at A−7/W55 on the three Panasonic WH-UQ units, which publish their
displacement, airflow and compressor (a rotary without injection, the
machine the single-stage cycle represents). With the defaults all
three points are within it:

.. list-table::
    :header-rows: 1
    :widths: 26 14 14 16 30

    * - Unit, A−7/W55
      - Catalogue COP
      - Model
      - Difference
      - At the solved point
    * - WH-UQ09HE8 (R410A, 9 kW)
      - 2.02
      - 1.884
      - −6.7 %
      - pressure ratio 7.0, 65 rev/s, overall efficiency 0.576
    * - WH-UQ12HE8 (R410A, 12 kW)
      - 1.92
      - 1.896
      - −1.2 %
      - pressure ratio 7.1, 87 rev/s, overall efficiency 0.580
    * - WH-UQ16HE8 (R410A, 16 kW)
      - 1.86
      - 1.844
      - −0.8 %
      - pressure ratio 7.4, 79 rev/s, overall efficiency 0.574

All three deliver the published duty below the 120 rev/s ceiling, so each
COP is compared (:doc:`/validation/ashpb-parity`). WH-UQ09HE8 is the closest to
the tolerance, and the gate is met as it is written. At A−7 the default
outdoor humidity (relative humidity 0.84) deposits frost on the coil, and the
latent heat it gives up raises the evaporating temperature
(:ref:`ashpb-wet-outdoor-coil`).

All three points are solved inside the data of the maps (pressure ratio,
speed and evaporating temperature; ``efficiency_extrapolated`` is false at
each), which reach a pressure ratio of 12.67 at an evaporating temperature
of −30 °C. Of the machines without
injection, the six rotaries of the parity set, the 12 points evaluated at
−7 °C run −0.7 % on average (:doc:`/validation/ashpb-parity`).

**Vapour injection, which the model does not have.** The Panasonic T-CAP M
units (WH-WXG09/12/16, R290) are sold with an injection scroll; a
single-stage cycle (`Refused: outside the models`_) cannot hold their
efficiency or their discharge temperature at these pressure ratios. Their
A−7/W55 and A−7/W65 points (−15.7 and −12.2 % at 9 kW, −7.4 and −5.7 % at
12 kW, +0.6 and +1.0 % at 16 kW) are therefore reported beside the gate, not
part of it. They stay in the parity results of :doc:`/validation/index`,
where the four injection machines (with the Samsung flash-injection unit) run
−1.4 % on average and the six without injection +2.7 %.

For a result: at outdoor temperatures below about 2 °C and leaving water at
55 °C or more, the three single-stage machines of the gate run 1 to 7 %
below their catalogues, and a machine with injection runs from 16 % below
its catalogue (9 kW) to 1.0 % above it (16 kW) at these points.

A short checklist for any result
================================

.. code-block:: python

   ok = (df["failure_reason"] == "none") & df["converged"]
   running = df["hp_is_on"]
   below_range = df["failure_reason"] == "compressor_min_speed"
   reduced = running & (df["capacity_clamped"] == "max")
   if "runtime_fraction [-]" in df:  # boiler simulations only
       fraction = df["runtime_fraction [-]"]
       part_step = (fraction > 0) & (fraction < 1)

A request below the compressor's operating range leaves the unit off.
For unmet demand, check ``Q_unmet [W]`` or ``Q_dhw_unmet [W]`` where available.
Use ``efficiency_extrapolated`` to identify points outside the compressor
data, and ``capacity_binding`` for the limit a reduced point is held by. ``tmhp.OperatingLimitWarning`` says the
same things once, in words: at construction for a set point the compressor
envelope does not reach, from ``analyze_steady`` for a point that does not run
or runs below the request, and at the end of ``analyze_dynamic`` with the
steps stopped or limited and what they left unserved
(``df.attrs["operating_limits"]``; :ref:`operating-limit-warning`). Before a
simulation, ``hp.operating_range()`` solves the standard test conditions of
the machine's kind and says at which it runs, at which it runs reduced, and
what stops the rest (:ref:`operating-range`).
