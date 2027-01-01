================
Scope and limits
================

TMHP computes a heat pump from its nameplate (:doc:`/getting-started/minimal-input`). It does not
reproduce one machine from its drawings, and it leaves some things out. This page is for the moment when
you have a result and want to know how far to trust it: what a running row says, how close the models
come to catalogues, what they simplify, and what they refuse to compute.

What a running result claims
============================

A row with ``hp_is_on == True``, ``converged == True`` and ``failure_reason == "none"`` is a closed
single-stage vapour-compression cycle. The energy balance holds, heat flows from warm to cold in every
heat exchanger, and the compressor is inside its envelope.

The row does not claim that

- the request was met: see ``capacity_clamped`` and ``Q_unmet [W]``, or ``Q_dhw_unmet [W]`` for hot
  water;
- the compressor ran for the whole step of a boiler simulation: see ``runtime_fraction [-]``;
- the compressor efficiency was read inside its data: see ``efficiency_extrapolated``.

A short checklist for any result
================================

For a table ``df`` from ``analyze_dynamic``, these lines name the rows to look at:

.. code-block:: python

   ok = (df["failure_reason"] == "none") & df["converged"]
   running = df["hp_is_on"]
   below_range = df["failure_reason"] == "compressor_min_speed"
   reduced = running & (df["capacity_clamped"] == "max")
   if "runtime_fraction [-]" in df:  # boiler simulations only
       fraction = df["runtime_fraction [-]"]
       part_step = (fraction > 0) & (fraction < 1)

Then look at ``Q_unmet [W]`` or ``Q_dhw_unmet [W]`` for the demand that was not served, at
``capacity_binding`` for the limit that holds a reduced point, and at ``efficiency_extrapolated`` for
points outside the compressor data. A request below the range of the compressor (``below_range``)
leaves the unit off (:doc:`/results/failure-reasons`).

``tmhp.OperatingLimitWarning`` says the same in words, once for each constructor, steady call or run
(:ref:`operating-limit-warning`). Before a simulation, ``hp.operating_range()`` solves the standard test
conditions of the machine and names what stops it (:ref:`operating-range`).

What has been compared with data
================================

The air-source models are compared with manufacturer catalogues, with no parameter fitted to them. The
ground- and water-source models have the same cycle, but no unit data has been compared with them.

.. list-table::
    :name: scope-comparison
    :header-rows: 1
    :widths: 37 15 23 25

    * - System COP
      - Units
      - Mean error
      - Mean absolute error
    * - ASHPB (air-to-water)
      - 10
      - +1.1 %
      - 6.3 %
    * - ASHP (air-to-air)
      - 5
      - −11.9 %
      - 12.3 %
    * - GSHP, GSHPB, WSHPB
      - none
      - not known
      - not known

The averages hide a pattern. An ASHPB comes out low where its coil frosts and high in warm air
(:doc:`/validation/ashpb-parity`), and an ASHP lower in cooling than in heating
(:doc:`/validation/ashp-parity`). :doc:`/validation/index` has every point and says which are not scored.

.. _high-lift-deficit:

High lift: hot water in cold weather
------------------------------------

At outdoor temperatures below about 2 °C and leaving water at 55 °C or more, the model gives three
machines with a single-stage compressor a COP 1 to 7 % below their catalogues. It has no vapour
injection: a machine with injection runs from 16 % below its catalogue (9 kW) to 1.0 % above it
(16 kW) at these points.

.. dropdown:: The three single-stage machines

   The acceptance gate for high lift (``validation/gate/high_lift_gate.yaml``; ``uv run python -m
   validation.gate.evaluate`` prints where it stands) is the catalogue COP within 10 % at A−7/W55 on the
   three Panasonic WH-UQ units. They publish their displacement, airflow and compressor, a rotary without
   injection, which is the machine the single-stage cycle represents. With the defaults all three points
   are within it:

   .. list-table::
       :class: stack-narrow stack-term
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

   All three deliver the published duty below the 120 rev/s ceiling, so each COP is compared
   (:doc:`/validation/ashpb-parity`). WH-UQ09HE8 is the closest to the tolerance, and the gate is met as
   it is written. At A−7 the default outdoor humidity (relative humidity 0.84) deposits frost on the coil,
   and the latent heat it gives up raises the evaporating temperature (:ref:`ashpb-wet-outdoor-coil`).

   All three points are solved inside the data of the maps (pressure ratio, speed and evaporating
   temperature; ``efficiency_extrapolated`` is false at each), which reach a pressure ratio of 12.67 at an
   evaporating temperature of −30 °C. Of the machines without injection, the six rotaries of the parity
   set, the 12 points evaluated at −7 °C run −0.7 % on average.

.. dropdown:: The machines with vapour injection

   The Panasonic T-CAP M units (WH-WXG09/12/16, R290) are sold with an injection scroll. A single-stage
   cycle cannot hold their efficiency or their discharge temperature at these pressure ratios. Their
   A−7/W55 and A−7/W65 points (−15.7 and −12.2 % at 9 kW, −7.4 and −5.7 % at 12 kW, +0.6 and +1.0 % at
   16 kW) are therefore reported beside the gate, not part of it. They stay in the parity results of
   :doc:`/validation/index`, where the four injection machines (with the Samsung flash-injection unit) run
   −1.4 % on average and the six without injection +2.7 %.

Simplified: computed, but approximately
=======================================

These parts are inside the models and return normal results, mostly without a flag in the row. Four of
them make a machine look better than it is: fans that always run at the flow of least power, starts that
cost nothing, an off state that draws nothing, and the hydraulic pump model, which takes a glycol loop as
water. One makes it look smaller: a discharge temperature that only a smaller duty holds down.

The refrigerant cycle
---------------------

- **One compressor's efficiencies for every machine.** The volumetric efficiency, the overall efficiency
  and the heat-loss share are three maps of one R290 scroll, the same for every refrigerant and size
  (:doc:`/concepts/shared/compressor`). Every speed below 30 or above 110 rev/s lies outside the data; the
  maps are extrapolated there and the row says ``efficiency_extrapolated``. If you know the COP of your
  machine, scale the maps to it (``compressor_scale``, :doc:`/validation/calibrated`).
- **Compressor losses as on one compressor.** The share of the input that leaves the shell as heat is
  that of the measured scroll, and a scale of the efficiency leaves it alone. ``T_ref_cmp_out [°C]``
  therefore follows the discharge temperatures of that compressor, not those of your machine.
- **Discharge temperature held by the duty alone.** A point whose discharge gas would be above
  ``T_dis_max`` runs at a smaller duty or is off, where a real unit may cool its suction or inject liquid
  or vapour. The limit binds on 17 of the 153 air-to-water catalogue points of the scored units, all R32:
  6 are delivered short and 11 are off. None of them is scored
  (:ref:`the limit against the catalogues <discharge-limit-against-catalogues>`). ``x_suction_min`` below
  1 lets the model cool the suction (:ref:`suction-cooling-option`), on maps fitted to dry suction and
  without evaluating whether the compressor tolerates it.
- **No pressure drop.** Heat exchangers and lines are isobaric, so ``P_ref_cmp_out [Pa]`` equals the
  condensing pressure.
- **Superheat and subcooling as set values.** The suction superheat is ``dT_superheat`` at every operating
  point, that of an expansion valve that always holds its set point. The subcooling is ``dT_subcool``, or
  less where the approach of the condenser admits only that. The refrigerant charge, which sets it in a
  unit, is not modelled (:ref:`fixed-superheat`).
- **One conductance for each heat exchanger.** A coil is one ε-NTU exchanger against the saturation
  temperature, with a ``UA`` that follows the flow. Desuperheating, fins and the distribution of the
  refrigerant are not resolved. Give the rating-point LMTD of your exchanger where you know it;
  :doc:`/validation/defaults` shows the spread of the default.
- **A steady cycle in every step.** Heat is stored in the tank and the borehole only. A start costs
  nothing: ``hp_starts [-]`` counts the starts, so that you can add a loss for each.
- **No standby power.** ``E_tot [W]`` is 0 in an off row. Crankcase heater, controls and an idling pump
  are not modelled; add their power for an annual balance.

Air side
--------

- **Dry air at one standard atmosphere.** Every coil takes the density of dry air at 101 325 Pa and at the
  temperature of its inlet. Altitude is left out: at 1 600 m the real density is 18 % lower
  (:ref:`ashp-air-density`).
- **Dehumidification only on request.** The indoor coil of an ASHP is dry, and all cooling sensible,
  until you give ``RH_room`` or ``RH_room_schedule``. The row then splits the duty into
  ``Q_iu_sensible [W]`` and ``Q_iu_latent [W]`` (:ref:`ashp-wet-coil`), with a sensible heat ratio above
  that of the catalogues (:doc:`/validation/indoor-coil`). The exergy of moist air is
  not modelled: on a row whose coil removes water, ``Xc_iu_hx [W]``, ``X_eff_iu_hx [-]`` and
  ``X_eff_sys [-]`` are NaN.
- **A dry indoor coil in GSHP.** The duty is all sensible. Do not compare it with a catalogue's *total*
  capacity where the air is humid. A request stated as the room's sensible load is not modelled; ASHP
  takes one with ``request_basis="sensible"`` (:ref:`ashp-sensible-request`).
- **Fans at the flow of least power.** Each operating point is the one of least total input that the fan
  limits allow, which is the favourable end of what a controller does. With the indoor flow of the default
  4 kW ASHP held at half of its largest, the COP is 13 to 16 % lower at half load and 25 to 33 % lower at
  nameplate load, which the unit then falls 1 to 3 % short of (:ref:`ashp-fan-control`). Equal limits hold
  a fan at one flow, for example ``dV_iu_fan_a_min`` and ``dV_iu_fan_a_max``
  (:doc:`/concepts/shared/fans`).
- **Frost as a correlation.** At and below 5 °C outdoors, ASHP and ASHPB lose capacity and efficiency by
  the frost multipliers of EnergyPlus, also in air too dry for frost. A defrost is in the mean, not
  resolved in time. EnergyPlus uses the constants with its coil-temperature correlation, and what they
  were fitted to is not known. EnergyPlus applies the multipliers to air-to-air DX coils; the boiler takes
  them unchanged. :doc:`/concepts/shared/frost` has the effect and the option that leaves dry air out.

Ground and source water
-----------------------

- **Ground of one material.** The ground is homogeneous and starts at one temperature. There is no
  seasonal wave from the surface, no gradient with depth and no groundwater flow
  (:doc:`/concepts/shared/ground-response`).
- **No ground history in a steady point.** ``analyze_steady`` takes the temperature you give
  (``T_source``, ``T_bhe_wall`` or the undisturbed ``Ts``), and the ground does not respond. Without
  ``T_bhe_wall``, ``T_bhe [°C]`` is calculated back from the load and can lie above ``Ts`` while heat is
  extracted. Use ``analyze_dynamic`` for the ground.
- **A loop liquid with constant properties.** The properties are those at 0 °C and stay constant in a
  run. The conductance of the loop exchanger is not reduced for the poorer heat transfer of a glycol; give
  a larger rating-point LMTD if you know it.
- **Parts of the ground model that assume water.** With a glycol loop, the hydraulic pump model gives too
  little pump power, and loop temperatures differ by about 0.1 K. A model whose ``source_fluid`` you
  chose says so in a ``UserWarning`` (:ref:`source-fluid`).
- **Source water as a temperature (WSHPB).** The body of water is not modelled. In ``analyze_dynamic``,
  ``Ts [°C]`` repeats the step's ``T_source_w_schedule`` value. In ``analyze_steady``, ``T_source`` is the
  loop fluid leaving the source-water coil and appears as ``T_bhe_f_out [°C]``; ``Ts [°C]`` there is the
  constructor's ``Ts`` (default 16 °C), not the input.

Demand side
-----------

- **No building.** ASHP and GSHP take the load and the room temperature as inputs. A load that is not met
  does not cool the room: ``Q_unmet [W]`` reports the shortfall, and returning it to the building model is
  up to you (:doc:`/integrations/index`).
- **A fully mixed tank.** The tank of a boiler has one temperature. Only GSHPB can resolve layers
  (``tank_model``, :ref:`gshpb-tank-backends`).
- **Hot water that is not delivered is not an error.** ``Q_dhw_unmet [W]`` gives the missing heat of each
  step, and a run ends with one ``DHWUnmetWarning`` (:ref:`hot-water-service`).
- **One duty and one power for each step.** The thermostat switches inside a step, and an operating
  limit ends a run inside it, but the heat and the power of the run are those of the cycle at its mean
  tank temperature. In a step that reaches the condensing limit and charges on at a reduced duty they
  are those of two cycles, one below the limit and one on it. :ref:`time-step-and-thermostat` shows
  what that leaves and helps to choose the step.

.. _refused-outside-models:

Refused: outside the models
===========================

A request outside the models is never returned as if it had been met. It fails at construction with an
error, returns the off state with a reason, or runs at the smaller duty that stays inside the limit, with
the limit named in ``capacity_binding``.

- **Transcritical cycles.** R744 at heating temperatures fails at construction, like any refrigerant
  whose critical temperature is not above the temperature it has to deliver (:doc:`refrigerant-and-coolprop`).
- **Mixtures you define yourself** (``HEOS::`` names). Construction fails with the default compressor
  (:doc:`refrigerant-and-coolprop`). Predefined blends such as R410A work.
- **Two-stage compression, injection and economisers.** The cycle is single-stage. Where a real unit needs
  them, the duty is reduced, the point is off (``"pr_above_max"``, ``"discharge_temp_above_max"``), or it
  runs with the COP of a single stage: the injection machines of the validation set run up to 16 % below
  their catalogues at A−7/W55 and A−7/W65, the 9 and 12 kW units below and the 16 kW one up to 1.0 %
  above (:ref:`high-lift-deficit`).
- **Operation beyond the compressor envelope.** Condensing above ``T_cond_max``, discharge above
  ``T_dis_max`` or a pressure ratio above 11 gives a reduced duty or the off state
  (:doc:`/results/operating-limits`).
- **A loop colder than its liquid allows.** The liquid stays 3 K above its freezing point: −8.0 °C for the
  25 % ethylene glycol of GSHP and GSHPB, 3 °C for the water of WSHPB. The duty is reduced
  (``capacity_binding == "source_fluid_freezing"``) or the unit is off (:ref:`source-fluid`).
- **A machine that cannot exist.** The constructor raises ``ReferenceStateError`` for a nameplate that the
  default compressor cannot deliver, or that lies outside the envelope
  (:doc:`/concepts/shared/compressor`).
- **Inputs outside their physical range.** NaN, a negative capacity or flow, kelvin where °C is expected, or
  a schedule of the wrong length raises ``ValueError`` before anything is computed.
- **Space heating and cooling from a water source.** There is no class for it (:doc:`/models/index`).
