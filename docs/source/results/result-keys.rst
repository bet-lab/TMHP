===========
Result keys
===========

Look up a key of the dictionary ``analyze_steady`` returns or a column of the
table ``analyze_dynamic`` returns.

.. raw:: html

   <form class="reference-lookup key-lookup" hidden>
     <div class="key-filters">
       <label>Key or word
         <input type="search" id="key-name" name="key" placeholder="cop_sys, [K], humidity …" autocomplete="off">
       </label>
       <label>Model
         <select id="key-model" name="model">
           <option value="">All models</option>
           <option>ASHP</option><option>GSHP</option>
           <option>ASHPB</option><option>GSHPB</option><option>WSHPB</option>
         </select>
       </label>
       <label>Method
         <select id="key-method" name="method">
           <option value="">Both</option>
           <option value="steady">analyze_steady</option><option value="dynamic">analyze_dynamic</option>
         </select>
       </label>
       <label>Part
         <select id="key-part" name="part"><option value="">All parts</option></select>
       </label>
       <button type="reset">Reset</button>
     </div>
     <output></output>
   </form>

.. container:: reference-links

   :ref:`Keys of solar and battery variants <variant-result-keys>`
   `Renamed keys`_
   :ref:`Check a run in code <how-to-branch-on-it>`
   :doc:`Diagnose a failure </results/failure-reasons>`

How to read a result
====================

A key names a quantity, its place and its unit. ``Q_ref_tank [W]`` is the
heat (``Q``) on the refrigerant side (``ref``) of the tank heat exchanger
(``tank``), in watts. A key without a bracket is a flag, a name or a plain
ratio.

.. list-table::
    :class: key-words
    :stub-columns: 1
    :widths: 14 86

    * - Quantity
      - ``Q`` heat, ``E`` electricity, ``T`` temperature, ``dT`` temperature difference, ``P`` pressure, ``h`` and ``s`` specific enthalpy and entropy, ``dV`` volume flow, ``m_dot`` mass flow, ``v`` velocity, ``w`` humidity ratio, ``X`` exergy
    * - Place
      - ``iu`` indoor unit, ``ou`` outdoor unit, ``tank``, ``mix`` mixing valve, ``bhe`` borehole, ``cmp`` compressor, ``exp`` expansion valve
    * - Stream
      - ``ref`` refrigerant, ``a`` air, ``w`` water, ``f`` loop liquid, each with ``in``, ``mid`` or ``out`` for where it is on its way

- **Heat and power are rates.** They are in watts, never joules. In a
  dynamic row they are means over the step, so energy is the column times
  ``dt [s]``.
- **A duty is named after the heat exchanger it crosses and is never
  negative.** ``mode`` says which side is the condenser. Only the request
  keeps its sign: ``Q_r_iu < 0`` asks for heating and ``Q_r_iu > 0`` for
  cooling, and ``Q_request [W]`` repeats it as given.
- **Off is 0, undefined is NaN.** An off row has ``hp_is_on ==
  False``, zero heat and power, and NaN for what does not exist without a
  running cycle (COP, refrigerant states, efficiencies).
  ``failure_reason`` separates "not asked to run" (``"none"``) from "could not
  run" (:doc:`/results/failure-reasons`).
- **A boiler can run for part of a step.** In a dynamic row,
  ``runtime_fraction [-]`` gives the share of the step the tank thermostat
  kept the compressor on. Rates are step averages. Temperatures, pressures
  and speed describe the running machine.

Under each key stand the models that report it: ASHP
(:class:`~tmhp.AirSourceHeatPump`), GSHP
(:class:`~tmhp.GroundSourceHeatPump`), ASHPB
(:class:`~tmhp.AirSourceHeatPumpBoiler`), GSHPB
(:class:`~tmhp.GroundSourceHeatPumpBoiler`) and WSHPB
(:class:`~tmhp.WaterSourceHeatPumpBoiler`). *steady only* and
*dynamic only* mean that the other method leaves the key out.

.. code-block:: python

   from tmhp import AirSourceHeatPump

   row = AirSourceHeatPump().analyze_steady(Q_r_iu=-9_000, T0=-25.0, T_a_room=20.0)

   row["failure_reason"]      # "none": the unit runs
   row["capacity_clamped"]    # "max": it delivers less than the 9 kW asked for
   row["capacity_binding"]    # "discharge_temperature": the discharge limit stops it
   row["Q_ref_iu [W]"]        # heat delivered, about 3.2 kW
   row["Q_unmet [W]"]         # the rest of the request, about 5.8 kW

Status and flags
================

Read these first. They say whether the numbers of a row are the operating
point you asked for, a reduced one, a time average or an off row.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``hp_is_on``

        all models
      - ``True`` when the compressor runs in this result (for a dynamic step: during any part of it).
    * - ``mode``

        all models
      - ``"heating"``, ``"cooling"`` or ``"off"``. The boilers only heat.
    * - ``converged``

        all models
      - The operating point closed: heat exchangers and compressor speed. ``False`` on a failed request, together with ``failure_reason``.
    * - ``converged_rps``

        all models
      - The compressor-speed solve met the duty inside ``rps_min`` … ``rps_max``.
    * - ``failure_reason``

        all models
      - ``"none"`` or the reason a requested operating point could not be solved. A failed request returns an off row. See :doc:`/results/failure-reasons`.
    * - ``capacity_clamped``

        all models
      - Which end of the machine's range stopped it short of the request. ``"max"``: more was asked than it can
        deliver. ``"min"``: less was asked than the compressor delivers at its minimum speed, so the unit stays off
        (``failure_reason == "compressor_min_speed"``, ``Q_min [W]``). ``None``: the request is met, or the unit is off for
        another reason.
    * - ``capacity_binding``

        all models
      - The limit behind ``capacity_clamped``. On a ``"min"`` row it is ``"compressor"`` (``rps_min``), on a running
        ``"max"`` row the limit the next larger duty runs into. ``None`` on every other row.

        .. dropdown:: The limits by name
           :class-container: key-more

           - ``"compressor"`` (``rps_max``), ``"discharge_temperature"``, ``"condensing_temperature"`` and
             ``"pressure_ratio"``: every model.
           - ``"cycle"``: ASHP and GSHP, a coil at the edge of the approach search.
           - ``"outdoor_coil"``: ASHPB.
           - ``"source_heat_exchanger"``: GSHPB and WSHPB.
           - ``"source_fluid_freezing"``: GSHP, GSHPB and WSHPB, the loop liquid at its freezing limit.

           One ``"max"`` row is off and has no limit to name: where the ground flow and the machine are solved together
           (:doc:`/concepts/shared/ground-flow`), a request above the speed ceiling is refused, not reduced. It carries
           ``failure_reason == "compressor_max_speed"``, ``None`` here and NaN in ``Q_max [W]``.
    * - ``efficiency_extrapolated``

        ASHP; steady only: GSHP, ASHPB, GSHPB, WSHPB
      - A default compressor efficiency is read outside the data of its maps at this point. Common at ordinary
        points: every speed below 30 rev/s, which is most of part load with the 15 rev/s floor, and every speed above
        110 rev/s.

        .. dropdown:: The range of the data
           :class-container: key-more

           The data cover the speeds 30–110 rev/s and the convex hull of the measured points in pressure ratio and
           evaporating saturation temperature (``T_ref_evap_sat [°C]``), which spans PR 1.44–12.67 and −30.2 to 25.1 °C.
           Outside it the maps are followed as they are, nothing is held. The factors of
           ``compressor_scale`` do not change the range.
    * - ``discharge_control``

        all models
      - The suction was cooled to hold ``T_dis_max`` (:ref:`suction-cooling-option`): a smaller superheat, then a wet suction. ``False`` in every row at the default, and in an off row. See ``dT_ref_superheat [K]`` and ``quality_ref_cmp_in [-]``.
    * - ``pr_floor_active``

        GSHP, ASHPB
      - The pressure ratio was raised to the floor ``PR_cycle_min`` and the cycle solved there.
    * - ``indoor_heat_direction_valid``

        ASHP, GSHP
      - The indoor air receives heat in heating and gives it up in cooling (with a wet coil: sensible plus latent, net of the fan heat). ``False`` makes ``cop_sys [-]`` NaN.
    * - ``ou_fan_flow_min_limit``

        ASHP, ASHPB
      - The outdoor fan runs at its smallest airflow (ASHPB: ``dV_fan_a_min``).
    * - ``ou_fan_flow_max_limit``

        ASHP, ASHPB
      - The outdoor fan runs at its largest airflow (ASHPB: ``dV_fan_a_max``).
    * - ``iu_fan_flow_min_limit``

        ASHP, GSHP
      - The indoor fan runs at its smallest airflow.
    * - ``iu_fan_flow_max_limit``

        ASHP, GSHP
      - The indoor fan runs at its largest airflow.

Request, capacity and part load
===============================

What was asked for, what was delivered, and how a request beyond the range
was answered.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``Q_request [W]``

        all models
      - The duty asked for, on every row, with the sign it was given: ``Q_r_iu`` (negative heats, positive cools)
        or ``Q_ref_tank``. On a ``"max"`` row the shortfall is this less the heat delivered.

        .. dropdown:: What it counts, by model
           :class-container: key-more

           - **ASHP, GSHP:** refrigerant-side coil heat, the basis of ``Q_ref_iu [W]``. In cooling that is the coil's total
             heat (sensible plus latent with a wet coil) before the indoor fan's heat, not the net heat the room receives
             (ASHP: ``Q_room_sensible [W]``).
           - **ASHP with** ``request_basis="sensible"``: that net sensible heat, to compare with ``Q_room_sensible [W]``.
           - **A boiler's** ``analyze_steady``: the ``Q_ref_tank`` argument.
           - **A boiler's dynamic step:** ``hp_capacity`` when the thermostat called the compressor during the step, whether
             it ran or failed, and 0 when it did not. The duty asked for over the whole step is ``Q_request [W]`` times
             ``runtime_fraction [-]``.
    * - ``Q_unmet [W]``

        ASHP, GSHP
      - Part of the request not delivered, ≥ 0: the size of ``Q_request [W]`` less ``Q_ref_iu [W]``, or less
        ``Q_room_sensible [W]`` with ``request_basis == "sensible"`` (zero within 1e-4 of the request, the tolerance it is
        matched to). Its sum times the time step is a schedule's unmet energy.
    * - ``request_basis``

        ASHP
      - What ``Q_request [W]`` and ``Q_unmet [W]`` count, as the argument of the same name asked: ``"total"``
        (default), the refrigerant-side heat of the indoor coil, or ``"sensible"``, the net sensible heat of the room air.
        Every other key means the same on either basis; ``Q_max [W]`` and ``Q_min [W]`` are coil heat. On every row, off ones
        included.
    * - ``request_solves [-]``

        ASHP with ``request_basis="sensible"``
      - How many solves on the total basis the search for the request took: 0 for a zero request, otherwise 1
        to 12. A row that took all twelve and falls short away from the ceiling (``Q_unmet [W]`` above zero,
        ``capacity_clamped`` not ``"max"``) is one where no duty tried met the request
        (:ref:`ASHP sensible load example <ashp-sensible-request>`).
    * - ``Q_max [W]``

        all models
      - On a running ``"max"`` row the duty delivered, which is the ceiling. NaN on every other row. In a boiler's
        dynamic step it is the running machine's, not the step mean: ``Q_ref_tank [W]`` is ``Q_max [W]`` times
        ``runtime_fraction [-]``.
    * - ``Q_min [W]``

        ASHP, GSHP; steady only: ASHPB, GSHPB, WSHPB
      - On a ``"min"`` row the least duty the search found at the minimum speed, a magnitude. NaN otherwise. A
        diagnostic, not a threshold: each request is decided by its own search (:mod:`tmhp.min_capacity`). With frost (ASHP,
        ASHPB) it is the mean over frosting and defrost.
    * - ``PLR_request [-]``

        steady only: ASHPB
      - Requested duty over ``hp_capacity``, on every row.
    * - ``PLR_delivered [-]``

        steady only: ASHPB
      - Delivered duty over ``hp_capacity`` (0 on an off or failed row).
    * - ``runtime_fraction [-]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Share of the step the tank thermostat kept the compressor on. Heat, flow and power of the row are means
        over the whole step; temperatures, pressures and speed are those of the running machine
        (:ref:`one step as a chart <time-step-and-thermostat>`).
    * - ``hp_starts [-]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Number of compressor starts inside the step.
    * - ``hp_stop_reason``

        dynamic only: ASHPB, GSHPB, WSHPB
      - What ended the run before the thermostat did: ``"condensing_limit"`` at the compressor envelope,
        ``"boiling_limit"`` at the 100 °C cut-out. ``None`` on every other step. It is a normal end of the run, not a failure:
        ``failure_reason`` stays ``"none"``.

        .. dropdown:: When it is the condensing limit
           :class-container: key-more

           On a step in which the compressor envelope stopped the run, or kept it at the duty that holds the water around the
           coil at its stop, while the thermostat called (or a minimum run time held it). The stop is the end of the
           reduced-duty charge; with ``condensing_limit_control="stop"``, and where the reduced duty is withheld, it is
           the tank temperature at which the nameplate duty would condense above ``T_cond_max``. The row's heat and power
           are the step means.
    * - ``reduced_duty_fraction [-]``

        dynamic only: ASHPB, GSHPB, WSHPB with reduced-duty charging
      - Share of the step the compressor ran at reduced duty on the condensing limit, a part of ``runtime_fraction [-]``.
        0 on a step that did not. A boiler that always stops at the limit has neither this key nor the next: one with
        ``condensing_limit_control="stop"``, or a GSHPB with a stratified or hybrid tank.

        .. dropdown:: What such a row reports
           :class-container: key-more

           The reduced stretch lies past the tank temperature at which the nameplate duty condenses on ``T_cond_max``. The row
           has ``capacity_clamped == "max"`` and ``capacity_binding == "condensing_temperature"``. Its rates are the means of the
           full-duty and the reduced stretch, its temperatures, pressures and speed those of the stretch that ran longer.
    * - ``reduced_duty_withheld``

        dynamic only: ASHPB, GSHPB, WSHPB with reduced-duty charging
      - Why a step that ended on the condensing limit
        (``hp_stop_reason == "condensing_limit"``) did not go on at reduced duty. ``None`` on every other row, a stop at
        the boiling point included.

        .. dropdown:: What each value says
           :class-container: key-more

           Reduced-duty charging applies where the condensing limit governs the whole stretch from the tank
           temperature at which it leaves the nameplate duty to the charging limit; that is checked once per
           source state, with three cycles (:ref:`reduced-duty charging <reduced-duty-charging>`). Elsewhere
           the step is solved exactly as ``"stop"`` solves it, and this key names what withheld the charging:

           - the ``capacity_binding`` of the cycle that was held below the limit's duty, for example
             ``"source_fluid_freezing"``, ``"pressure_ratio"``, ``"outdoor_coil"``, ``"discharge_temperature"`` or
             ``"compressor"`` (the speed ceiling);
           - the ``failure_reason`` of the cycle that did not run, for example ``"source_fluid_freezing"`` or
             ``"discharge_temp_above_max"``;
           - ``"no_smaller_duty"`` where no continuous duty below the nameplate runs;
           - ``"cycle"`` where there is no name to give, in two cases. In the first, the stretch had qualified, but a cycle of
             the step itself had no operating point, missed the duty its stretch was integrated with by more than 0.1 % (less or
             more), or named another limit as holding it. In the second, a cycle of the check did not run and named no
             ``failure_reason``, or had ``"cycle"`` as its ``capacity_binding``. The value does not say which of these it was,
             nor which limit. Where it comes from the step's own cycle, which steps carry it depends on where their cycles land,
             so the charge can then depend on the step size.

.. index:: ! COP, ! electric power

Electrical power and COP
========================

All ``E_*`` are electrical input, ≥ 0, and 0 on an off row. COPs are NaN on an off or failed row, never 0.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``E_cmp [W]``

        all models
      - Compressor electrical input, ``ṁ (h_2s − h_1) / eta_ov`` (the inverter input, drive loss included; on a frosting row, the mean including that loss).
    * - ``Q_cmp_loss [W]``

        all models
      - Heat the compressor shell gives off, ``f_loss × E_cmp``: the electrical input less the gas's enthalpy rise ``ṁ (h_2 − h_1)`` on the running cycle (on a frosting row, ``f_loss`` times that row's ``E_cmp``). Zero on an off row.
    * - ``E_cmp_ref [W]``

        GSHP
      - Work the compressor does on the refrigerant, ``ṁ (h_cmp_out − h_cmp_in)``.
    * - ``E_cmp_loss [W]``

        GSHP
      - ``E_cmp − E_cmp_ref``: the shell heat loss (``Q_cmp_loss [W]``).
    * - ``E_ou_fan [W]``

        ASHP, ASHPB
      - Outdoor-fan electrical input.
    * - ``E_iu_fan [W]``

        ASHP, GSHP
      - Indoor-fan electrical input. Its heat is in the air leaving the indoor unit.
    * - ``E_pmp [W]``

        GSHP, GSHPB, WSHPB
      - Source-loop pump electrical input. It warms the loop fluid.
    * - ``E_cmp_plus_pmp [W]``

        GSHP, GSHPB
      - ``E_cmp + E_pmp``.
    * - ``E_tot [W]``

        all models
      - Whole electrical input of the row: compressor plus the family's fans or pump (and subsystem loads in composed variants).
    * - ``cop_ref [-]``

        all models
      - Refrigerant-side COP: the delivered duty (``Q_ref_iu`` or ``Q_ref_tank``) over ``E_cmp``.
    * - ``cop_sys [-]``

        all models
      - System COP. Boilers: ``Q_ref_tank / E_tot``. ASHP, GSHP: the heat the room air receives or gives up,
        ``|Q_a_iu_out − Q_a_iu_in|``, over ``E_tot`` (indoor-fan heat counted once, on the air). ASHP with a wet coil:
        ``Q_room_sensible + Q_iu_latent`` over ``E_tot``.

Heat rates
==========

``Q_ref_*`` are refrigerant-side duties. In heating the indoor unit or the
tank is the condenser, in cooling the indoor unit is the evaporator. Stream
keys (``Q_a_*``, ``Q_tank_w_*``, ``Q_mix_*``) are enthalpy flows
``ṁ c (T − T0)`` counted from the row's reference temperature ``T0`` and can
be negative; only their differences are heat rates.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``Q_ref_iu [W]``

        ASHP, GSHP
      - Indoor-coil duty on the refrigerant side, before indoor-fan heat: heat delivered in heating, heat removed in cooling. All sensible for a dry coil; with ``RH_room`` given (ASHP) the sum of ``Q_iu_sensible [W]`` and ``Q_iu_latent [W]``.
    * - ``Q_ref_ou [W]``

        ASHP, ASHPB
      - Outdoor-coil duty: heat absorbed from outdoor air in heating (and by the boiler), rejected to it in cooling.
        On a frosting row the net mean, what the defrost gives back to the coil taken off: the delivered heat less
        ``E_cmp − Q_cmp_loss``, which is less than ``m_dot_ref`` times the enthalpy difference across the evaporator
        (:ref:`the-averaged-row`).
    * - ``Q_ref_tank [W]``

        ASHPB, GSHPB, WSHPB
      - Heat the condenser delivers to the tank water.
    * - ``Q_ref_ground [W]``

        GSHP, GSHPB
      - Duty of the heat exchanger between refrigerant and ground-loop fluid: absorbed in heating, rejected in cooling.
    * - ``Q_ref_water [W]``

        WSHPB
      - Duty of the evaporator on the source-water loop: WSHPB's counterpart of ``Q_ref_ground [W]``, named by location like every heat duty.
    * - ``Q_bhe [W]``

        GSHP, GSHPB, WSHPB
      - Heat taken from the ground (or source water) by the loop: positive when extracted, negative when rejected in cooling. Differs from ``Q_ref_ground``/``Q_ref_water`` by the pump heat ``E_pmp``.
    * - ``Q_ou_a [W]``

        ASHPB
      - Heat the outdoor air gives up across the coil (air-side counterpart of ``Q_ref_ou``).
    * - ``Q_ou_sensible [W]``

        ASHP, ASHPB
      - Sensible heat across the outdoor coil, air side, before the outdoor fan: air heat capacity rate times ``|T_ou_a_in − T_ou_a_mid|``, ≥ 0. In heating the outdoor air's sensible heat; in cooling (ASHP) the heat the condenser rejects, all of the coil heat. 0 on an off row.
    * - ``Q_ou_latent [W]``

        ASHP, ASHPB
      - Latent heat of the water vapour the outdoor coil takes out of the outdoor air in heating. 0 for a dry coil
        and in cooling. ``Q_ou_sensible + Q_ou_latent`` is ``Q_ref_ou [W]``.

        .. dropdown:: How it is computed
           :class-container: key-more

           ``m_dot_ou_condensate [kg/s]`` times the latent heat at the evaporating temperature (sublimation below the triple
           point of water, 0.01 °C). The coil is dry above the outdoor air's dew point and with ``outdoor_wet_coil=False``. The
           sum holds within the coil solver's tolerance, 1e-5 of the duty.
    * - ``Q_a_iu_in [W]``

        ASHP, GSHP
      - Enthalpy flow of the air entering the indoor unit, from ``T0``.
    * - ``Q_a_iu_out [W]``

        ASHP, GSHP
      - Enthalpy flow of the dry air leaving the indoor unit (after the fan), from ``T0``.
        ``Q_a_iu_out − Q_a_iu_in`` is the sensible heat the room receives (negative in cooling), the indoor fan's heat
        counted: ``∓Q_room_sensible``. The latent heat of a wet coil is not in it.
    * - ``Q_iu_sensible [W]``

        ASHP
      - Sensible heat across the indoor coil, air side, before the indoor fan: air heat capacity rate times ``|T_iu_a_in − T_iu_a_mid|``, ≥ 0. All of the coil heat for a dry coil and in heating.
    * - ``Q_iu_latent [W]``

        ASHP
      - Latent heat the indoor coil takes from the room air in cooling. 0 unless ``RH_room`` is given and the coil is
        below the room air's dew point. ``Q_iu_sensible + Q_iu_latent`` is ``Q_ref_iu [W]``.

        .. dropdown:: How it is computed
           :class-container: key-more

           ``m_dot_iu_condensate [kg/s]`` times the latent heat of water at the evaporating temperature. The sum holds within the
           coil solver's tolerance, 1e-5 of the duty.
    * - ``Q_room_sensible [W]``

        ASHP
      - Net sensible heat the room air gives up in cooling (``Q_iu_sensible − E_iu_fan``) or receives in heating
        (``Q_iu_sensible + E_iu_fan``). This, not ``Q_ref_iu [W]``, is the sensible load a zone model takes off its air
        node.

        .. dropdown:: Sign, moisture and the sensible request
           :class-container: key-more

           It is the coil's sensible heat with the indoor fan's heat counted, the magnitude of ``Q_a_iu_out − Q_a_iu_in``, and
           negative in cooling where the fan heat exceeds the coil's sensible cooling. The moisture the zone loses is
           ``m_dot_iu_condensate [kg/s]``. With ``request_basis="sensible"`` it is what the request is matched with
           (:ref:`ASHP sensible load example <ashp-sensible-request>`).
    * - ``Q_tank_loss [W]``

        ASHPB, GSHPB, WSHPB
      - Heat lost through the tank wall to its surroundings (``T_sur``); 0 in ``analyze_steady``.
    * - ``Q_tank_w_in [W]``

        ASHPB
      - Enthalpy flow of the make-up water entering the tank, from ``T0``.
    * - ``Q_tank_w_out [W]``

        ASHPB; dynamic only: GSHPB, WSHPB
      - Enthalpy flow of the hot water leaving the tank, from ``T0``.
    * - ``Q_mix_sup_w_in [W]``

        ASHPB
      - Enthalpy flow of the mains water entering the mixing valve, from ``T0``.
    * - ``Q_mix_w_out [W]``

        ASHPB
      - Enthalpy flow of the mixed water delivered to the tap, from ``T0``; 0 when nothing is drawn.
    * - ``Q_dhw_request [W]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Hot-water heat the step was asked for: scheduled draw at the set point ``T_mix_w_out``, counted from the mains temperature.
    * - ``Q_dhw_unmet [W]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Part of ``Q_dhw_request`` not delivered, ≥ 0 (water left below the set point, or a level-varying tank cut the draw).

Compressor and cycle
====================

Values of the running machine. On an off row speeds and flows are 0 and efficiencies NaN.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``cmp_rpm [rpm]``

        all models
      - Compressor speed (``cmp_rpm [rpm] / 60`` in revolutions per second, the unit of ``rps_min`` and ``rps_max``).
    * - ``n_star [-]``

        all models
      - Compressor speed over the rated speed ``rps_rated``.
    * - ``pr_cmp [-]``

        all models
      - Compressor pressure ratio, discharge over suction pressure.
    * - ``eta_v [-]``

        all models
      - Volumetric efficiency at this point, ``ṁ / (ρ_1 V N)``; it may exceed one.
    * - ``eta_ov [-]``

        all models
      - Overall efficiency at this point, ``ṁ (h_2s − h_1) / E_cmp``, with ``E_cmp [W]`` the inverter input.
    * - ``f_loss [-]``

        all models
      - Heat-loss share at this point, ``Q_cmp_loss / E_cmp``: the share of the electrical input that leaves the shell instead of reaching the gas.
    * - ``m_dot_ref [kg/s]``

        all models
      - Refrigerant mass flow.
    * - ``rho_ref_cmp_in [kg/m3]``

        all models
      - Refrigerant density at the compressor suction.
    * - ``dT_ref_superheat [K]``

        all models
      - Suction superheat the cycle ran at: the set value ``dT_superheat`` (:ref:`fixed-superheat`). Smaller
        only where ``discharge_control`` is true, and 0 with a wet suction.
    * - ``quality_ref_cmp_in [-]``

        all models
      - Vapour quality at the compressor suction: 1 for a dry suction, below 1 (down to ``x_suction_min``) where ``discharge_control`` wetted it.

Refrigerant state points
========================

Every model reports the same seven points of the cycle from both methods. An
off or failed row carries NaN.

.. drawing:: state-points
   :name: result-state-points
   :alt: Pressure against enthalpy: the refrigerant leaves the evaporator as saturated vapour, enters the compressor superheated at cmp_in, leaves it at cmp_out, passes cond_sat_v and cond_sat_l while it condenses, reaches the expansion valve subcooled at exp_in and enters the evaporator at exp_out.

   The points on the cycle. ``cond_sat_v`` is the dew point and
   ``cond_sat_l`` the bubble point of the condensing pressure.

.. list-table::
    :class: state-index
    :header-rows: 1
    :widths: 24 19 19 19 19

    * - Point
      - Temperature
      - Pressure
      - Specific enthalpy
      - Specific entropy
    * - Compressor suction
      - ``T_ref_cmp_in [°C]``
      - ``P_ref_cmp_in [Pa]``
      - ``h_ref_cmp_in [J/kg]``
      - ``s_ref_cmp_in [J/(kg·K)]``
    * - Compressor discharge
      - ``T_ref_cmp_out [°C]``
      - ``P_ref_cmp_out [Pa]``
      - ``h_ref_cmp_out [J/kg]``
      - ``s_ref_cmp_out [J/(kg·K)]``
    * - Expansion-valve inlet (subcooled liquid)
      - ``T_ref_exp_in [°C]``
      - ``P_ref_exp_in [Pa]``
      - ``h_ref_exp_in [J/kg]``
      - ``s_ref_exp_in [J/(kg·K)]``
    * - Expansion-valve outlet (evaporator inlet)
      - ``T_ref_exp_out [°C]``
      - ``P_ref_exp_out [Pa]``
      - ``h_ref_exp_out [J/kg]``
      - ``s_ref_exp_out [J/(kg·K)]``
    * - Saturated vapour at the evaporating pressure
      - ``T_ref_evap_sat [°C]``
      - ``P_ref_evap_sat [Pa]``
      - ``h_ref_evap_sat [J/kg]``
      - ``s_ref_evap_sat [J/(kg·K)]``
    * - Saturated vapour at the condensing pressure (dew point)
      - ``T_ref_cond_sat_v [°C]``
      - ``P_ref_cond_sat_v [Pa]``
      - ``h_ref_cond_sat_v [J/kg]``
      - ``s_ref_cond_sat_v [J/(kg·K)]``
    * - Saturated liquid at the condensing pressure (bubble point)
      - ``T_ref_cond_sat_l [°C]``
      - ``P_ref_cond_sat_l [Pa]``
      - ``h_ref_cond_sat_l [J/kg]``
      - ``s_ref_cond_sat_l [J/(kg·K)]``

.. dropdown:: Blends: which of the two condensing temperatures is meant
   :class-container: key-more

   For a pure refrigerant the two are equal. For a zeotropic blend they
   differ by the glide (R407C: about 4.5 K; R410A: 0.1 K). The cycle
   condenses at the bubble point, ``T_ref_cond_sat_l``, and the exergy of the
   condenser's heat uses it. The condensing limit ``T_cond_max`` is a
   dew-point temperature, ``T_ref_cond_sat_v``
   (:mod:`tmhp.compressor_envelope`). ``T_ref_evap_sat`` is the dew
   temperature of the evaporating pressure, the pressure the cycle is fixed
   at. A blend enters the evaporator colder than that (``T_ref_exp_out``), by
   the part of the glide it still has to evaporate through.

Air side
========

``T0`` is the reference (dead-state) temperature of the row, from which the enthalpy and exergy flows are
counted. It is also the outdoor air at the outdoor coil of ASHP and ASHPB and around the collector or PV array
of a solar or battery variant. On GSHP, GSHPB and WSHPB without such a subsystem it does not change ``cop_sys``
or ``E_tot``.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``T0 [°C]``

        all models
      - ``T0`` given for the row: the reference temperature of the enthalpy and exergy flows, and the outdoor air at an outdoor coil (ASHP, ASHPB) or a solar collector or PV array.
    * - ``T_a_room [°C]``

        ASHP, GSHP
      - Room air temperature given for the row.
    * - ``RH_room [-]``

        ASHP
      - Room relative humidity the wet indoor coil was solved with (fraction): the ``RH_room`` given for a cooling row. NaN where none applies (not given, heating, a row not asked to cool).
    * - ``w_iu_a_in [kg/kg]``

        ASHP
      - Humidity ratio of the air entering the indoor coil [kg water per kg dry air]: room air at ``T_a_room`` and ``RH_room``, one standard atmosphere. NaN without ``RH_room [-]``.
    * - ``w_iu_a_out [kg/kg]``

        ASHP
      - Humidity ratio of the air leaving the indoor coil, and the unit (the fan does not change it): the supply air's. Equal to ``w_iu_a_in`` where the coil is dry or the unit off; NaN without ``RH_room [-]``.
    * - ``SHR_iu [-]``

        ASHP
      - Sensible heat ratio of the indoor coil, ``Q_iu_sensible / (Q_iu_sensible + Q_iu_latent)``: 1 for a dry coil and in heating, below 1 where the coil condenses water, NaN on an off row. The coil's own ratio (gross); a catalogue's is usually net of the fan heat.
    * - ``m_dot_iu_condensate [kg/s]``

        ASHP
      - Water the indoor coil condenses out of the room air: the air's dry mass flow times ``w_iu_a_in − w_iu_a_out``. 0 for a dry coil.
    * - ``w_ou_a_in [kg/kg]``

        ASHP, ASHPB
      - Humidity ratio of the outdoor air entering the outdoor coil [kg water per kg dry air]. NaN where that coil is
        not an evaporator (ASHP cooling, an ASHP row not asked to heat).

        .. dropdown:: How it is computed
           :class-container: key-more

           From ``T0`` and the outdoor relative humidity (``RH_out``, else the frost model's, else 0.84) at one standard
           atmosphere.
    * - ``w_ou_a_out [kg/kg]``

        ASHP, ASHPB
      - Humidity ratio of the air leaving the outdoor coil, and the unit: at most saturated at ``T_ou_a_mid``. Equal to ``w_ou_a_in`` where the coil is dry or the unit off; NaN where ``w_ou_a_in`` is.
    * - ``m_dot_ou_condensate [kg/s]``

        ASHP, ASHPB
      - Water the outdoor coil takes out of the outdoor air in heating, as condensate above 0.01 °C and as frost
        below. 0 for a dry coil.

        .. dropdown:: How it is computed
           :class-container: key-more

           The air's dry mass flow times ``w_ou_a_in − w_ou_a_out``, a mean over a frost cycle. The frost layer itself, and the
           defrost that melts it, are the frost model's (:mod:`tmhp.defrost`).
    * - ``T_ou_a_in [°C]``

        ASHP, ASHPB
      - Air entering the outdoor coil (equals ``T0``).
    * - ``T_ou_a_mid [°C]``

        ASHP, ASHPB
      - Air leaving the outdoor coil, before the fan.
    * - ``T_ou_a_out [°C]``

        ASHP, ASHPB
      - Air leaving the outdoor unit, fan heat included.
    * - ``T_iu_a_in [°C]``

        ASHP, GSHP
      - Air entering the indoor coil (equals ``T_a_room``).
    * - ``T_iu_a_mid [°C]``

        ASHP, GSHP
      - Air leaving the indoor coil, before the fan.
    * - ``T_iu_a_out [°C]``

        ASHP, GSHP
      - Supply air, fan heat included.
    * - ``dV_ou_a [m3/s]``

        ASHP, ASHPB
      - Outdoor airflow, a volume at the coil inlet temperature. On a frosting row it is scaled with ``Q_ref_ou [W]``,
        so that ``T_ou_a_mid`` stays that of the frost-free coil.
    * - ``dV_iu_a [m3/s]``

        ASHP, GSHP
      - Indoor airflow, a volume at the coil inlet temperature.
    * - ``v_ou_a [m/s]``

        ASHP, ASHPB
      - Face velocity at the outdoor coil.
    * - ``v_iu_a [m/s]``

        ASHP, GSHP
      - Face velocity at the indoor coil.
    * - ``UA_ou [W/K]``

        steady only: ASHPB
      - Outdoor-coil conductance at this airflow. Where the coil has area to spare
        (:ref:`fixed-superheat`), that of the area in use; ``NTU_ou`` and ``epsilon_ou`` likewise.
    * - ``NTU_ou [-]``

        steady only: ASHPB
      - Outdoor-coil number of transfer units at this airflow.
    * - ``epsilon_ou [-]``

        steady only: ASHPB
      - Outdoor-coil effectiveness.
    * - ``UA_iu_rated [W/K]``

        GSHP
      - Rated indoor-coil conductance of the machine (echo of the model value).
    * - ``indoor_approach [K]``

        GSHP
      - Temperature difference between room air and refrigerant saturation the indoor coil ran at.
    * - ``Q_iu_HX_available [W]``

        GSHP
      - Heat the indoor coil transfers at the solved approach (running machine).
    * - ``Q_iu_ref_required [W]``

        GSHP
      - Refrigerant duty the indoor coil has to carry (running machine). A requirement of the solved cycle, not the caller's request (that is ``Q_request [W]``).
    * - ``iu_hx_capacity_margin [W]``

        GSHP
      - Available minus required indoor-coil heat at the solved airflow; 0 when balanced.
    * - ``iu_hx_min_flow_margin [W]``

        GSHP
      - The same margin at the smallest indoor airflow.
    * - ``iu_hx_max_flow_margin [W]``

        GSHP
      - The same margin at the largest indoor airflow.

Frost and defrost (ASHP, ASHPB)
===============================

On every ASHP and ASHPB row; neutral (0 or 1) in cooling, above the frosting limit and with ``defrost=False``. In an ASHPB dynamic frame ``E_defrost``, ``Q_defrost`` and the two frost-free rates are step averages like the other rates. See :doc:`/concepts/shared/frost`.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``defrost_fraction [-]``

        ASHP, ASHPB
      - Fraction of the compressor's runtime spent defrosting.
    * - ``frost_capacity_factor [-]``

        ASHP, ASHPB
      - Heating-capacity multiplier of the frosted coil, defrost time included; 1 without frost.
    * - ``frost_power_factor [-]``

        ASHP, ASHPB
      - Input-power multiplier of the frosted coil; 1 without frost.
    * - ``E_defrost [W]``

        ASHP, ASHPB
      - Mean compressor power spent defrosting (part of ``E_cmp``).
    * - ``Q_defrost [W]``

        ASHP, ASHPB
      - Mean heat a reverse-cycle defrost takes from the room (ASHP) or from the tank water (ASHPB).
    * - ``Q_ref_iu_frost_free [W]``

        ASHP
      - Indoor-coil duty of the frost-free cycle the row was solved at.
    * - ``Q_ref_tank_frost_free [W]``

        ASHPB
      - Condenser duty of the frost-free cycle the row was solved at; equal to ``Q_ref_tank [W]`` without frost.
    * - ``E_tot_frost_free [W]``

        ASHP, ASHPB
      - Electrical input of that frost-free cycle.
    * - ``RH_out [-]``

        ASHP, ASHPB
      - Outdoor relative humidity the frost correction used (fraction); NaN where no correction applies.
    * - ``T_frost_coil [°C]``

        ASHP, ASHPB
      - Outdoor-coil temperature the frost correction was evaluated at: the row's own ``T_ref_evap_sat [°C]`` by
        default, ``0.82 T0 − 8.589`` with ``DefrostModel(coil_temperature="correlation")``. NaN where no correction was
        evaluated (off, failed, cooling, ``defrost=False``).

Ground and source-water loop
============================

The loop fluid is named from the borehole's side: ``T_bhe_f_in`` *enters the borehole*, i.e. leaves the heat
pump (the coldest fluid in heating); ``T_bhe_f_out`` leaves the borehole and enters the heat pump. WSHPB
reuses these names for its source-water coil.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``Ts [°C]``

        GSHP, GSHPB, WSHPB
      - Undisturbed ground temperature (WSHPB: source-water temperature) of the model or step.
    * - ``T_bhe [°C]``

        GSHP, GSHPB, WSHPB
      - Borehole-wall temperature. Dynamic: the ground response to the load history. ``analyze_steady`` without ``T_bhe_wall``: the wall temperature that returns fluid at the given source temperature, back-calculated from the load, not a ground response. WSHPB: the source-water temperature.
    * - ``T_bhe_f [°C]``

        GSHP, GSHPB, WSHPB
      - Mean loop-fluid temperature, ``(T_bhe_f_in + T_bhe_f_out) / 2``.
    * - ``T_bhe_f_in [°C]``

        GSHP, GSHPB, WSHPB
      - Fluid entering the borehole = leaving the heat pump: the temperature the freezing limit of the loop liquid applies to. Step mean in a dynamic boiler row.
    * - ``T_bhe_f_out [°C]``

        GSHP, GSHPB, WSHPB
      - Fluid leaving the borehole = entering the heat pump.
    * - ``T_bhe_f_running [°C]``

        dynamic only: GSHPB, WSHPB
      - Mean loop-fluid temperature while the compressor runs (NaN on a step without a run).
    * - ``T_bhe_f_in_running [°C]``

        dynamic only: GSHPB, WSHPB
      - Fluid leaving the heat pump while the compressor runs: the coldest loop temperature of the step.
    * - ``T_bhe_f_out_running [°C]``

        dynamic only: GSHPB, WSHPB
      - Fluid entering the heat pump while the compressor runs: what the step's cycle was solved against.
    * - ``T_bhe_wall [°C]``

        steady only: GSHP
      - Echo of the ``T_bhe_wall`` argument; NaN when it was not given.
    * - ``dV_bhe_f [m3/s]``

        GSHP, GSHPB, WSHPB
      - Loop volume flow (total, all boreholes).
    * - ``ground_flow [m3/s]``

        GSHP, GSHPB
      - Loop volume flow as the ground-flow controller set it.
    * - ``ground_flow_ratio``

        GSHP, GSHPB
      - Loop flow over the rated flow ``ground_flow_ref_lpm``.

        .. dropdown:: When the unit is off
           :class-container: key-more

           NaN when the coupled ground-flow solve (:doc:`/concepts/shared/ground-flow`) finds no flow that runs the requested
           point; 0 otherwise, also when the solve finds one and a limit checked after it (the loop-liquid freezing limit, for
           example) turns the unit off. The coupled solve runs for a prescribed ``ground_flow_lpm`` and whenever the loop leaves
           its default: ``optimal_power`` control, variable UA or borehole resistance, the hydraulic pump or a pump map,
           ``dp_aux_ref`` above zero, or a constant flow other than ``ground_flow_ref_lpm``.
    * - ``ground_flow_control``

        GSHP, GSHPB
      - ``"constant"`` or ``"optimal_power"``: how the loop flow was chosen.
    * - ``ground_flow_at_min``

        GSHP, GSHPB
      - The loop flow sits on its lower limit.
    * - ``ground_flow_at_max``

        GSHP, GSHPB
      - The loop flow sits on its upper limit.
    * - ``m_dot_borehole [kg/s]``

        GSHP, GSHPB
      - Mass flow through one borehole.
    * - ``R_b_eff [mK/W]``

        GSHP, GSHPB
      - Borehole thermal resistance used at this flow.
    * - ``UA_ground [W/K]``

        GSHP, GSHPB
      - Conductance of the fluid-to-refrigerant heat exchanger at this flow.
    * - ``UA_ground_rated [W/K]``

        GSHP
      - Its rated value (echo of the model value).
    * - ``ground_approach [K]``

        GSHP, GSHPB with the coupled ground-flow solve
      - Temperature difference between the loop fluid and the refrigerant saturation the ground-side heat exchanger ran at.
    * - ``ground_balance``

        GSHP
      - ``"equality"`` when the ground-side heat exchanger carries exactly the duty; ``"slack_bound"`` when it
        has area to spare at the smallest approach, in heating the one the superheat admits
        (:ref:`fixed-superheat`); ``"slack_floor"`` when the pressure-ratio floor leaves it oversized in
        cooling.
    * - ``Q_HX_available [W]``

        GSHP, GSHPB
      - Heat the ground-side heat exchanger can transfer at the solved approach (running machine): the duty,
        or more where it has area to spare (:ref:`fixed-superheat`).
    * - ``Q_ref_required [W]``

        GSHP, GSHPB
      - Refrigerant duty it has to carry (running machine): the source-side heat the solved cycle needs, not the caller's request (that is ``Q_request [W]``).
    * - ``hx_capacity_margin [W]``

        GSHP, GSHPB
      - ``Q_HX_available − Q_ref_required``; 0 when balanced, positive where the exchanger has area to spare.
    * - ``hx_capacity_ratio``

        GSHP, GSHPB
      - ``Q_HX_available / Q_ref_required``; NaN when off.
    * - ``hx_feasible``

        GSHP, GSHPB
      - The ground-side heat exchanger carries the duty: the margin is within tolerance of 0, or positive at
        the smallest approach the superheat admits.
    * - ``source_hx_residual [W]``

        GSHP, GSHPB, WSHPB
      - Closure residual of the source-side heat exchanger (ground loop, source water): the refrigerant duty
        minus the heat the whole exchanger could carry at the solved approach, ≈ 0 on a solved point (GSHP in
        cooling: the ground-side condenser). Negative where the evaporator runs with area to spare at the
        smallest approach the superheat admits (:ref:`fixed-superheat`); the row's heat flows are the cycle's
        there too. The pair of ``tank_hx_residual [W]``.
    * - ``pump_speed_ratio``

        GSHP, GSHPB
      - The pump map's speed fraction at the operating point (``pump_map``, with the hydraulic pump model); NaN for a
        running unit without a pump map.

        .. dropdown:: When the unit is off
           :class-container: key-more

           0, except when the coupled ground-flow solve finds no flow that runs the requested point: then the value of the
           diagnostic row it reports (NaN, 0 or a speed fraction).
    * - ``pump_efficiency``

        GSHP, GSHPB
      - Pump efficiency used; NaN when off.
    * - ``ground_pressure_drop [Pa]``

        GSHP, GSHPB
      - Loop pressure drop; NaN unless the hydraulic pump model is on.
    * - ``ground_pressure_drop_bhe [Pa]``

        GSHP, GSHPB
      - Its borehole part.
    * - ``ground_pressure_drop_aux [Pa]``

        GSHP, GSHPB
      - Its part outside the boreholes (``dp_aux_ref``).
    * - ``ground_pressure_drop_total [Pa]``

        GSHP, GSHPB
      - Same value as ``ground_pressure_drop [Pa]``.
    * - ``approach_solver_success``

        GSHP, GSHPB
      - The coupled ground-flow solve found the ground approach (``False`` when that solver is not used).
    * - ``approach_at_bound``

        GSHP, GSHPB
      - The solved ground approach sits on a bound of its search band; in heating the lower bound is the
        smallest approach the superheat admits.
    * - ``flow_optimizer_success``

        GSHP, GSHPB
      - The flow optimiser of ``ground_flow_control="optimal_power"`` succeeded (``False`` otherwise).
    * - ``flow_optimizer_nfev``

        GSHP, GSHPB
      - Number of flow candidates it evaluated.
    * - ``flow_bound_active``

        GSHP, GSHPB
      - The optimal flow sits on a flow limit.

Tank and hot water
==================

Boilers only. Flows are step means in a dynamic row. A stream that does not flow reports 0 for its flow, its
enthalpy flow and its exergy flow, and NaN for its temperature: on a step without a draw ``dV_mix_w_out``,
``Q_mix_w_out`` and ``X_mix_w_out`` are 0 and ``T_mix_w_out`` is NaN.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``T_tank_w [°C]``

        ASHPB, GSHPB, WSHPB
      - Tank water temperature: the argument in ``analyze_steady``, the end-of-step temperature in a dynamic row.
    * - ``T_tank_w_start [°C]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Tank water temperature at the start of the step.
    * - ``T_tank_w_in [°C]``

        ASHPB, GSHPB, WSHPB
      - Temperature of the make-up water entering the tank: the mains water, or the preheated water of a variant that preheats it (solar thermal).
    * - ``T_sup_w [°C]``

        ASHPB
      - Mains water temperature, before any preheating; the same as ``T_tank_w_in [°C]`` without one.
    * - ``T_makeup_w [°C]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Mains water temperature of the step, before any preheating: the value of ``T_sup_w_schedule``, or without one the model's ``T_sup_w`` (ASHPB) or ``T_tank_w_in`` (GSHPB, WSHPB).
    * - ``T_mix_w_out [°C]``

        ASHPB, GSHPB, WSHPB
      - Temperature of the water delivered by the mixing valve; NaN when nothing is drawn.
    * - ``dV_mix_w_out [m3/s]``

        ASHPB, GSHPB, WSHPB
      - Mixed hot water delivered to the tap. This and the three flows below are 0 when the water does not flow.
    * - ``dV_mix_sup_w_in [m3/s]``

        ASHPB, GSHPB, WSHPB
      - Mains water entering the mixing valve.
    * - ``dV_tank_w_out [m3/s]``

        ASHPB, GSHPB, WSHPB
      - Hot water leaving the tank.
    * - ``dV_tank_w_in [m3/s]``

        ASHPB, GSHPB, WSHPB
      - Make-up water entering the tank.
    * - ``tank_level [-]``

        ASHPB, GSHPB, WSHPB
      - Tank fill fraction, 1 = full. ASHPB reports it in dynamic runs only when the level can vary
        (``tank_always_full=False`` or ``prevent_simultaneous_flow=True``).
    * - ``tank_level_start [-]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Tank fill fraction at the start of the step.
    * - ``dT_ref_tank [K]``

        GSHPB, WSHPB; steady only: ASHPB
      - Condensing approach the cycle ran at: condensing temperature minus tank temperature.
    * - ``tank_hx_residual [W]``

        GSHPB, WSHPB; steady only: ASHPB
      - Imbalance left in the tank heat-exchanger closure; 0 unless it could not be bracketed.
    * - ``UA_tank_hx [W/K]``

        steady only: ASHPB
      - Tank heat-exchanger conductance (echo of the model value).
    * - ``C_w_tank [W/K]``

        steady only: ASHPB
      - Heat-capacity flow of the water pumped through the condenser; NaN for a coil immersed in the tank (no ``m_dot_w``).
    * - ``epsilon_tank_hx [-]``

        steady only: ASHPB
      - Effectiveness of the condenser against that water flow; NaN for an immersed coil.

Time
====

Every dynamic frame carries the time of its rows; the index stays the step number. Row ``i`` covers
``i·dt_s`` to ``(i+1)·dt_s``.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``time [s]``

        dynamic only: all models
      - Start of the step, seconds from the start of the run (``i·dt_s``). A boiler's ``step()`` row carries the ``current_time_s`` it was given.
    * - ``time [h]``

        dynamic only: all models
      - The same in hours.
    * - ``dt [s]``

        dynamic only: all models
      - Length of the step.

Exergy
======

The part of a heat or a stream that could become work, counted from the row's ``T0 [°C]`` as the dead state.
``analyze_dynamic`` reports it in every model, ``analyze_steady`` in ASHP only (``postprocess=True``, the default).
The terms of the cycle are NaN or 0 on a row without a running cycle. The efficiency of a whole system is that of a period, not of a row:
`Exergy efficiency of a period`_.

Exergy by part
--------------

What a part is fed with, what it consumes and what share it passes on. Electricity is pure exergy: ``X_cmp [W]`` is the
same number as ``E_cmp [W]``. A heat counts at the refrigerant's saturation temperature, the tank loss at the tank
temperature.

.. list-table::
    :class: exergy-index
    :header-rows: 1
    :widths: 16 20 20 23 21

    * - Part
      - Heat or electricity
      - Exergy consumed
      - Efficiency
      - Entering and leaving
    * - Compressor
      - ``X_cmp [W]`` all models
      - ``Xc_cmp [W]`` all models
      - ``X_eff_cmp [-]`` ASHP, GSHP, ASHPB
      - ``X_in_cmp [W]`` ``X_out_cmp [W]`` ASHP, GSHP
    * - Expansion valve
      -
      - ``Xc_exp [W]`` all models
      - ``X_eff_exp [-]`` ASHP, GSHP, ASHPB
      - ``X_in_exp [W]`` ``X_out_exp [W]`` ASHP, GSHP
    * - Outdoor coil
      - ``X_ref_ou [W]`` ASHP, ASHPB
      - ``Xc_ou_hx [W]`` ASHP, ASHPB
      - ``X_eff_ou_hx [-]`` ASHP, ASHPB
      - ``X_in_ou_hx [W]`` ``X_out_ou_hx [W]`` ASHP
    * - Outdoor fan
      - ``X_ou_fan [W]`` ASHP, ASHPB
      - ``Xc_ou_fan [W]`` ASHP, ASHPB
      - ``X_eff_ou_fan [-]`` ASHP, ASHPB
      - ``X_in_ou_fan [W]`` ``X_out_ou_fan [W]`` ASHP
    * - Indoor coil
      - ``X_ref_iu [W]`` ASHP, GSHP
      - ``Xc_iu_hx [W]`` ASHP, GSHP
      - ``X_eff_iu_hx [-]`` ASHP, GSHP
      - ``X_in_iu_hx [W]`` ``X_out_iu_hx [W]`` ASHP, GSHP
    * - Indoor fan
      - ``X_iu_fan [W]`` ASHP, GSHP
      - ``Xc_iu_fan [W]`` ASHP, GSHP
      - ``X_eff_iu_fan [-]`` ASHP, GSHP
      - ``X_in_iu_fan [W]`` ``X_out_iu_fan [W]`` ASHP, GSHP
    * - Loop pump
      - ``X_pmp [W]`` GSHP, GSHPB, WSHPB
      - ``Xc_pmp [W]`` GSHP, GSHPB, WSHPB
      - ``X_eff_pmp [-]`` GSHP
      - ``X_in_pmp [W]`` ``X_out_pmp [W]`` GSHP
    * - Source heat exchanger
      - ``X_ref_ground [W]`` GSHP, GSHPB ``X_ref_water [W]`` WSHPB
      - ``Xc_bhe_hx [W]`` GSHP ``Xc_ground [W]`` GSHPB ``Xc_water [W]`` WSHPB
      - ``X_eff_bhe_hx [-]`` GSHP
      - ``X_in_bhe_hx [W]`` ``X_out_bhe_hx [W]`` GSHP
    * - Tank heat exchanger
      - ``X_ref_tank [W]`` ASHPB, GSHPB, WSHPB
      - ``Xc_ref_tank [W]`` ASHPB, GSHPB, WSHPB
      - ``X_eff_ref_tank [-]`` ASHPB
      -
    * - Tank
      - ``X_tank_loss [W]`` ASHPB, GSHPB, WSHPB
      - ``Xc_tank [W]`` ASHPB, GSHPB, WSHPB
      - ``X_eff_tank [-]`` ASHPB
      -
    * - Mixing valve
      -
      - ``Xc_mix [W]`` ASHPB, GSHPB, WSHPB
      - ``X_eff_mix [-]`` ASHPB
      -
    * - Whole machine
      - ``X_tot [W]`` all models
      -
      -
      -

.. dropdown:: What the balances count
   :class-container: key-more

   An efficiency is ``1 − Xc / X_in``.

   - **Indoor coil:** ``Xc_iu_hx [W]`` and ``X_eff_iu_hx [-]`` are NaN on an
     ASHP row whose coil removes water (``Q_iu_latent [W]`` > 0). The
     refrigerant side carries the latent heat there and the air side only the
     thermal exergy of dry air, so ``X_in_iu_hx − X_out_iu_hx`` is not what
     the coil destroys.
   - **Compressor:** ``Xc_cmp [W]`` is its shell loss ``Q_cmp_loss [W]`` and
     ``T0`` times the entropy gain of the gas.
   - **Outdoor coil:** refrigerant and outdoor air in, less refrigerant and
     air (before the fan) out.
   - **Outdoor coil under frost:** the compressor work that frost and defrost
     take, ``E_cmp − Q_cmp_loss − m_dot_ref (h_ref_cmp_out − h_ref_cmp_in)``,
     is spent at the outdoor coil (:ref:`the-averaged-row`). It is in
     ``X_out_cmp [W]``, ``X_in_ou_hx [W]`` and ``Xc_ou_hx [W]``, not in
     ``Xc_cmp [W]``.
   - **Source heat exchanger:** GSHP's ``Xc_bhe_hx [W]`` covers both
     streams, the refrigerant from the expansion valve to the compressor
     inlet (superheating included; the reverse in cooling) and the loop
     liquid from the pump to the borehole. ``Xc_ground [W]`` and
     ``Xc_water [W]`` are the liquid's exergy drop across the evaporator less
     the exergy of its heat at the evaporating temperature. The suction
     superheating is not in them, which makes about 1 % at the default
     machine.
   - **Tank:** ``Xc_tank [W]`` includes the exergy of the tank's heat loss,
     ``X_tank_loss [W]``.

Exergy of the streams
---------------------

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``X_ref_cmp_in [W]``, ``X_ref_cmp_out [W]``, ``X_ref_exp_in [W]``, ``X_ref_exp_out [W]``

        ASHP; dynamic only: GSHP, ASHPB, GSHPB, WSHPB
      - Refrigerant at the compressor suction and discharge and at the expansion-valve inlet and outlet.
    * - ``x_ref_cmp_in [J/kg]``, ``x_ref_cmp_out [J/kg]``, ``x_ref_exp_in [J/kg]``, ``x_ref_exp_out [J/kg]``

        ASHP; dynamic only: GSHP, ASHPB, GSHPB, WSHPB
      - The same per kilogram of refrigerant.
    * - ``X_a_ou_in [W]``, ``X_a_ou_mid [W]``, ``X_a_ou_out [W]``

        ASHP; dynamic only: ASHPB
      - Outdoor air entering the coil, between coil and fan, and leaving the unit.
    * - ``X_a_iu_in [W]``, ``X_a_iu_mid [W]``, ``X_a_iu_out [W]``

        ASHP; dynamic only: GSHP
      - Indoor air at the same three places. This is the thermal exergy of a dry air stream, heat capacity rate times ``(T − T0) − T0 ln(T / T0)``, also with a wet ASHP coil: the exergy of moisture is not modelled.
    * - ``X_bhe_f_in [W]``, ``X_bhe_f_out [W]``

        dynamic only: GSHP, GSHPB, WSHPB
      - Loop liquid entering the borehole at ``T_bhe_f_in [°C]`` and leaving it at ``T_bhe_f_out [°C]`` (WSHPB: the source-water loop).
    * - ``X_evap_in [W]``

        dynamic only: GSHP
      - Loop liquid entering the heat pump, after the pump.
    * - ``X_tank_w_in [W]``, ``X_tank_w_out [W]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Make-up water entering the tank and hot water leaving it.
    * - ``X_mix_sup_w_in [W]``, ``X_mix_w_out [W]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Mains water entering the mixing valve and the mixed water delivered. The latter is 0 when nothing is drawn.
    * - ``X_feed_w [W]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - All the mains water taken in, at ``T_makeup_w [°C]``: the tank's make-up, before any preheating, and the cold side of the mixing valve.
    * - ``X_defrost [W]``, ``X_tot_frost_free [W]``

        ASHP; dynamic only: ASHPB
      - The same numbers as ``E_defrost [W]`` and ``E_tot_frost_free [W]``.
    * - ``X_cmp_ref [W]``, ``X_cmp_loss [W]``

        dynamic only: GSHP
      - The same numbers as ``E_cmp_ref [W]`` and ``E_cmp_loss [W]``.
    * - ``X_cmp_plus_pmp [W]``

        dynamic only: GSHP, GSHPB
      - The same number as ``E_cmp_plus_pmp [W]``.

.. _exergy-of-a-period:

Exergy efficiency of a period
-----------------------------

A tank or a battery stores exergy, so a row can deliver more exergy than it
takes in, or none of it. The exergy efficiency of a system therefore belongs
to a period, and the results have no column for it.
`enex-analysis-engine <https://github.com/bet-lab/enex-analysis-engine>`__
computes it: ``period_exergy_efficiency`` of its module
``enex_analysis.exergy_efficiency`` takes a dynamic result, or consecutive
rows of one, and reads ``dt [s]`` and the first four columns below. They are
step means and finite on every row. A variant with a battery adds
``Xst_ess [W]`` (:ref:`variant-result-keys`).

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``X_serv_net [W]``

        ASHP; dynamic only: GSHP, ASHPB, GSHPB, WSHPB
      - Net exergy of the service. Boilers: the hot water delivered less all the mains water taken in for it, ``X_mix_w_out − X_feed_w``. ASHP, GSHP: what the room air gains, ``X_a_iu_out − X_a_iu_in``, 0 on an off row. Negative where the water or the air ends nearer the dead state than it began.
    * - ``X_grid_fuel [W]``

        ASHP; dynamic only: GSHP, ASHPB, GSHPB, WSHPB
      - Exergy bought: the electricity ``X_tot [W]``, with the pump of a solar collector loop and a UV lamp, or what the grid supplies of it in a variant with a PV array, ``E_grid_import [W]``.
    * - ``X_natural_in [W]``

        ASHP; dynamic only: GSHP, ASHPB, GSHPB, WSHPB
      - Exergy taken from nature, at least 0: from the ground or the source water, ``X_bhe_f_out − X_bhe_f_in``, and the light a solar variant absorbs, ``X_sol_stc [W]`` or ``X_sol [W]``. 0 for ASHP and for ASHPB without a solar variant: the outdoor air is the dead state.
    * - ``Xst_tank [W]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - Change of the exergy of the tank water over the step, negative while the tank gives it back.

        .. dropdown:: How it is taken
           :class-container: key-more

           ``C·L·[(T − T0) − T0·ln(T / T0)]`` at the end of the step less that at its start, over ``dt [s]``. ``C`` is
           the heat capacity of the full tank and ``L`` its level; both ends take the row's ``T0 [°C]``. A multi-node
           tank is the sum over its nodes. 0 on every row of a table given to ``postprocess_exergy`` without
           ``dt [s]``, ``T_tank_w_start [°C]`` and ``tank_level_start [-]``.
    * - ``X_ratio_ref_to_tank [-]``

        dynamic only: ASHPB, GSHPB, WSHPB
      - ``X_ref_tank [W]`` over ``X_cmp [W]``: the exergy the refrigerant gives the tank per unit of compressor electricity. Not an efficiency, since what the source gives is not in the denominator. NaN on a step without a run.

.. dropdown:: What the columns count
   :class-container: key-more

   - **Ground and source water.** The net exergy is ``X_bhe_f_out −
     X_bhe_f_in`` of each row, and 0 where it is negative: a unit that takes heat
     from ground or water colder than the outdoor air, or puts heat into ground
     warmer than it, gives exergy up and takes none. Sunlight that a variant puts
     into the ground counts when the collector absorbs it, and again as the
     ground's when the heat pump draws on it, so the efficiency of
     ``GSHPB_STC_ground`` and ``GSHPB_STC_routed`` is a low estimate.
   - **Collector.** The light is that of every step the collector works in, the
     part of the step it idles included. A step it does not work in has none.
   - **PV array.** The light is all the array absorbs, the part whose power is
     discarded included.
   - **Dehumidification.** The air's exergy is that of a dry air stream, so the
     water a wet indoor coil removes is not part of ``X_serv_net [W]``.
   - **Changing outdoor temperature.** Each row takes its own ``T0 [°C]`` as the
     dead state. ``Xst_tank [W]`` times ``dt [s]``, summed over a period, is the
     difference of the tank's exergy at its two ends only if ``T0`` does not
     change.
   - **Steps with two duties.** A boiler that reaches its condensing limit can
     run a part of a step at full duty and another part below it
     (``reduced_duty_fraction [-]`` above 0 and below
     ``runtime_fraction [-]``), and be off for what is left. The row has the
     mean heat and power over the step, but the condensing temperature of the
     part that ran longer and the loop temperatures at the mean heat of the
     running time. Exergy taken at these temperatures is not the sum over the
     two parts. On days of R32 and R410A boilers at −10 to
     25 °C outdoors, in steps of 60 to 1800 s, such a row was off by up to 7 %
     in ``X_ratio_ref_to_tank [-]``, 45 % in ``Xc_tank [W]`` and 1.2 W in
     ``X_natural_in [W]``, and in steps of 60 s by up to 0.3 %, 2 % and 0.03 W.
     Over the day ``Xc_tank [W]`` was off by up to 1.3 % and the exergy
     efficiency by less than 0.03 %.

:class:`~tmhp.GroundSourceHeatPumpEmpirical` keeps its last step as
attributes, among them ``X_serv_net``, ``X_grid_fuel`` and ``X_natural_in``.

Keys that appear only in some results
=====================================

An option can add a column. A solar collector, a PV array or a battery adds
the :ref:`keys of its variant <variant-result-keys>`. ``row.keys()`` and
``df.columns`` list what your model, method and options return. A value that
does not exist is ``None`` or NaN, for example an off step's COP; ``isna()``
finds both.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 34 66

    * - Key
      - Meaning
    * - ``failure_detail``

        GSHP; steady only: ASHPB, GSHPB, WSHPB
      - Which check rejected the point (:doc:`/results/failure-reasons`). ``None`` unless a boiler fails with ``cycle_invalid``, ASHPB with ``hx_not_converged``, or GSHP, GSHPB or WSHPB with ``source_fluid_freezing``.
    * - ``dV_mix_w_out_unmet [m3/s]``

        dynamic only: ASHPB, GSHPB, WSHPB with ``tank_always_full=False`` or ``prevent_simultaneous_flow=True``
      - Scheduled hot-water flow the tank could not supply at its lowest level.
    * - ``T_tank_w_top [°C]``, ``T_tank_w_bottom [°C]``, ``T_tank_w_out [°C]``

        dynamic only: GSHPB with ``tank_model="stratified"`` or ``"hybrid"``
      - Top-node, bottom-node and draw-off temperatures of the multi-node tank.
    * - ``T_tank_w_geomean_start [°C]``, ``T_tank_w_geomean [°C]``

        dynamic only: GSHPB with ``tank_model="stratified"`` or ``"hybrid"``
      - Geometric mean of the absolute temperature of the tank's water by volume, at the start and the end of the step. With the arithmetic mean ``T_tank_w [°C]`` it gives the exergy of all the nodes.
    * - ``T_ref_cond_sat_l_peak [°C]``

        dynamic only: GSHPB with ``tank_model="stratified"`` or ``"hybrid"``
      - Highest condensing temperature (bubble point) of the step's run, NaN on a step without one. ``T_ref_cond_sat_l [°C]`` on the same row is the mean over the run, the temperature the row's power belongs to.

        .. dropdown:: Which level it is
           :class-container: key-more

           The level the run ends on when it warms the water around the
           coil, and the condensing limit on a step held at the envelope
           stop. No heated node ends the step above it.
    * - ``E_uv [W]``, ``Q_uv_tank [W]``

        dynamic only: ASHPB, GSHPB, WSHPB with ``uv=``
      - Power of the ultraviolet lamp and the heat it gives the tank water, both step means. ``E_tot [W]`` includes the lamp, the COPs do not (:doc:`/concepts/shared/subsystems`).
    * - ``ground_temperature_residual [K]``, ``candidate_ground_flow_ratio``, ``flow_optimizer_method``

        GSHP, GSHPB with the coupled ground-flow solve
      - Diagnostics of that solve (:doc:`/concepts/shared/ground-flow`): the gap left between the loop and the
        borehole-wall temperatures, the flow ratio at which a point that failed was tried, and how the optimal flow was
        found. A GSHP row has all three, NaN or ``None`` where one does not apply, a GSHPB row only those that apply.

Renamed keys
============

Each quantity has one key in every model. The results carry only the new
names: code that reads an old one gets a ``KeyError`` (a dictionary) or a
missing column (a frame). There is no alias and no warning. The `changelog
<https://github.com/bet-lab/TMHP/blob/main/CHANGELOG.md>`__ tells when each
key changed.

.. dropdown:: Old names and what replaces them

    .. list-table::
        :class: former-index
        :header-rows: 1
        :widths: 32 28 40

        * - Old key
          - New key
          - Note
        * - ``eta_is [-]``, ``eta_em [-]``

            GSHP, GSHPB
          - none
          - Removed: no isentropic or electromechanical efficiency is defined. The compressor reports ``eta_ov [-]``, ``f_loss [-]`` and ``Q_cmp_loss [W]``.
        * - ``eta_cmp_isen [-]``, ``eta_cmp [-]``

            all models
          - none
          - Removed: no isentropic or electromechanical efficiency is defined. The compressor reports ``eta_ov [-]``, ``f_loss [-]`` and ``Q_cmp_loss [W]``.
        * - ``eta_cmp_vol [-]``

            all models
          - ``eta_v [-]``
          - The volumetric efficiency of the compressor maps.
        * - ``pressure_ratio``

            GSHP
          - ``pr_cmp [-]``
          - The *value* ``"pressure_ratio"`` of ``capacity_binding`` is unchanged.
        * - ``pr_clamped``

            ASHPB
          - ``pr_floor_active``
          - GSHP's name for the same condition.
        * - ``Q_ref_tank_request [W]``

            ASHPB
          - ``Q_request [W]``
          - The duty requested, including on failed rows.
        * - ``Q_tank_load [W]``

            GSHPB, WSHPB
          - ``Q_request [W]``
          - Already on every row. The dynamic ``Q_tank_load [W]`` was a step mean: ``Q_request [W]`` times ``runtime_fraction [-]``. A steady row that failed reported 0 there; ``Q_request [W]`` is the duty asked for.
        * - ``ground_flow_ref_ratio``

            GSHP, GSHPB
          - ``ground_flow_ratio``
          - Always the same value.
        * - ``fan_flow_min_limit``, ``fan_flow_max_limit``

            ASHPB
          - ``ou_fan_flow_min_limit``, ``ou_fan_flow_max_limit``
          - As ASHP. :func:`tmhp.hx_fan.calc_fan_operating_point` keeps its own ``fan_flow_min_limit`` / ``fan_flow_max_limit``.
        * - ``cmp_rps [rev/s]``

            GSHP, GSHPB
          - removed
          - ``cmp_rpm [rpm] / 60``.
        * - ``T_cond [°C]``

            GSHPB, WSHPB
          - ``T_ref_cond_sat_l [°C]``
          - Always the same value.
        * - ``err_Q_evap [W]``

            GSHP
          - ``source_hx_residual [W]``
          - Source heat-exchanger residual.
        * - ``err_Q_ground [W]``

            GSHPB
          - ``source_hx_residual [W]``
          - The pair of ``tank_hx_residual [W]``.
        * - ``err_Q_water [W]``

            WSHPB
          - ``source_hx_residual [W]``
          - The pair of ``tank_hx_residual [W]``.
        * - ``X_bhe_in [W]``, ``X_bhe_out [W]``

            GSHPB, WSHPB
          - ``X_bhe_f_in [W]``, ``X_bhe_f_out [W]``
          - GSHP's name: the flow exergy of the loop fluid at ``T_bhe_f_in`` / ``T_bhe_f_out``, the same definition in the three families.
        * - ``Xc_ref_ou [W]``, ``X_eff_ref_ou [-]``

            ASHPB
          - ``Xc_ou_hx [W]``, ``X_eff_ou_hx [-]``
          - ASHP's name: the same control volume (refrigerant and outdoor air through the outdoor coil) and the same formula.
        * - ``X_eff_ref [-]``

            ASHPB, GSHPB, WSHPB
          - ``X_ratio_ref_to_tank [-]``
          - The same value. It is a ratio, not an efficiency.
        * - ``X_eff_sys [-]``

            all models
          - none
          - Removed: the exergy efficiency of a system is that of a period (`Exergy efficiency of a period`_).
        * - ``ex_eff_sys [-]``

            ASHPB, GSHPB with a PV array
          - none
          - Removed: the exergy efficiency of a system is that of a period (`Exergy efficiency of a period`_).
        * - ``x_ref_cmp_in [-]``

            all models
          - ``quality_ref_cmp_in [-]``
          - The vapour quality at the compressor suction. ``x_ref_cmp_in [J/kg]``, the specific exergy there, keeps its name.
        * - ``capacity_ratio [-]``, ``part_load_factor [-]``, ``E_cycling_loss [W]``

            ASHP, GSHP; steady only: ASHPB, GSHPB, WSHPB
          - removed
          - No on/off cycling mean is computed at the speed floor: a request without an operating point is the off row (``failure_reason == "compressor_min_speed"`` below the minimum speed), so there is no capacity ratio, part-load factor or cycling loss to report.
        * - ``X_cycling_loss [W]``

            ASHP; dynamic only: GSHP
          - removed
          - No cycling loss is computed, electrical or exergetic.
        * - ``runtime_fraction [-]``

            ASHP, GSHP; steady only: ASHPB, GSHPB, WSHPB
          - removed
          - A steady row runs continuously or is off. A boiler's dynamic step keeps it: the share of the step the tank thermostat kept the compressor on.
