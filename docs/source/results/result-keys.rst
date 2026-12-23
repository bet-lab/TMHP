===========
Result keys
===========

Look up a dictionary key from ``analyze_steady`` or a column from
``analyze_dynamic``. The letters **(s)** and **(d)** mark keys that appear only
in steady results or only in dynamic runs.

.. raw:: html

   <form class="reference-lookup key-lookup" hidden>
     <div class="key-filters">
       <label>Key or unit
         <input type="search" id="key-name" name="key" placeholder="cop_sys, [W], …" autocomplete="off">
       </label>
       <label>Model
         <select id="key-family" name="model">
           <option value="">All models</option>
           <option>ASHP</option><option>GSHP</option>
           <option>ASHPB</option><option>GSHPB</option><option>WSHPB</option>
         </select>
       </label>
       <label>Unit
         <select id="key-unit" name="unit"><option value="">All units</option></select>
       </label>
       <button type="reset">Reset</button>
     </div>
     <output></output>
     <div class="key-matches"></div>
   </form>

.. container:: reference-links

   `Status and flags`_
   `Electrical power and COP`_
   `Renamed keys`_
   :doc:`Diagnose a failure </results/failure-reasons>`

How to read a result
====================

- **The unit is in the key.** ``E_cmp [W]`` is in watts, ``T_tank_w [°C]`` in
  degrees Celsius, ``dV_ou_a [m3/s]`` in cubic metres per second. A key
  without a bracket is a flag (``bool``), a name (``str``) or a plain ratio.
- **Everything is a rate.** Heat and power are in watts, never joules. In a
  dynamic row they are means over the step, so energy is the column times
  ``dt [s]``.
- **Location, not role.** Heat duties are named after the heat exchanger they
  cross (``Q_ref_iu``, ``Q_ref_ou``, ``Q_ref_tank``, ``Q_ref_ground``) and are
  never negative; ``mode`` says which of them is the condenser.
- **The request is signed, the result is not.** ``Q_r_iu < 0`` asks for
  heating and ``Q_r_iu > 0`` for cooling; ``Q_request [W]`` repeats it as
  given, ``Q_ref_iu [W]`` is the magnitude delivered.
- **Off is 0, undefined is NaN.** An off row has ``hp_is_on ==
  False``, zero heat and power, and NaN for what does not exist without a
  running cycle (COP, refrigerant states, efficiencies).
  ``failure_reason`` separates "not asked to run" (``"none"``) from "could not
  run" (:doc:`/results/failure-reasons`).
- **Below the minimum speed the unit stays off.** If the compressor at
  ``rps_min`` delivers more than requested at every point tried, the row has
  ``failure_reason == "compressor_min_speed"`` and ``capacity_clamped == "min"``.
  The search reports the least delivery it found in ``Q_min [W]``. This
  diagnostic depends on the request (:mod:`tmhp.min_capacity`).
- **A boiler can run for part of a step.** In a dynamic row,
  ``runtime_fraction [-]`` gives the share of the step the tank thermostat
  kept the compressor on. Rates are step averages. Temperatures, pressures
  and speed describe the running machine.

In the *Where* column a family name alone covers both methods.
``(s)`` means steady only, ``(d)`` means dynamic only and ``all`` covers
all five families. A qualifier names the option required for that key.
The families are ASHP
(:class:`~tmhp.AirSourceHeatPump`), GSHP
(:class:`~tmhp.GroundSourceHeatPump`), ASHPB
(:class:`~tmhp.AirSourceHeatPumpBoiler`), GSHPB
(:class:`~tmhp.GroundSourceHeatPumpBoiler`) and WSHPB
(:class:`~tmhp.WaterSourceHeatPumpBoiler`).

.. code-block:: python

   from tmhp import AirSourceHeatPump

   row = AirSourceHeatPump().analyze_steady(Q_r_iu=-9_000, T0=-15.0, T_a_room=20.0)

   row["failure_reason"]      # "none": the unit runs
   row["capacity_clamped"]    # "max": it delivers less than the 9 kW asked for
   row["capacity_binding"]    # "compressor": the speed ceiling stops it
   row["Q_ref_iu [W]"]        # heat delivered, about 4.5 kW
   row["Q_unmet [W]"]         # the rest of the request, about 4.5 kW

Status and flags
================

Keys without a unit bracket are flags or names. Read these first: they say whether the numbers of the row
are an operating point, a reduced one, a time average, or an off row, with zero delivered heat and operating power.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``hp_is_on``
      - all
      - ``True`` when the compressor runs in this result (for a dynamic step: during any part of it).
    * - ``mode``
      - all
      - ``"heating"``, ``"cooling"`` or ``"off"``. The boilers only heat.
    * - ``converged``
      - all
      - The operating point closed: heat exchangers and compressor speed. ``False`` on a failed request, together with ``failure_reason``.
    * - ``converged_rps``
      - all
      - The compressor-speed solve met the duty inside ``rps_min`` … ``rps_max``.
    * - ``failure_reason``
      - all
      - ``"none"`` or the reason a requested operating point could not be solved. A failed request returns an off row. See :doc:`/results/failure-reasons`.
    * - ``capacity_clamped``
      - all
      - ``"min"`` when the unit stays off because the compressor delivers too much at its minimum speed (``failure_reason == "compressor_min_speed"``, ``Q_min [W]``). ``"max"`` when the request exceeds the available duty. ``None`` when the request is met or the unit is off for another reason.
    * - ``capacity_binding``
      - all
      - On a ``"min"`` row, ``"compressor"`` (``rps_min``). On a ``"max"`` row, the limit the next larger duty runs into: ``"compressor"`` (``rps_max``), ``"discharge_temperature"``, ``"condensing_temperature"``, ``"pressure_ratio"``, ``"cycle"`` (ASHP, GSHP: a coil at the edge of the approach search), ``"outdoor_coil"`` (ASHPB), ``"source_heat_exchanger"`` (GSHPB, WSHPB), ``"source_fluid_freezing"`` (GSHP, GSHPB, WSHPB: the loop liquid at its freezing limit). ``None`` when no limit applies.
    * - ``efficiency_extrapolated``
      - ASHP, GSHP (s), ASHPB (s), GSHPB (s), WSHPB (s)
      - A default compressor efficiency is evaluated outside the data of its maps at this point: the speeds 30–110 rev/s and the convex hull of the measured points in pressure ratio and evaporating saturation temperature (``T_ref_evap_sat [°C]``), which spans PR 1.44–12.67 and −30.2 to 25.1 °C. Outside it the maps are followed as they are, nothing is held, so the flag is common at ordinary points: every speed below 30 rev/s, which is most of part load with the 15 rev/s floor, and every speed above 110 rev/s. With shape factors in ``compressor_scale`` the overall-efficiency map is checked at the transformed speed and pressure ratio.
    * - ``discharge_control``
      - all
      - The discharge-temperature control acted: suction superheat reduced, then wet suction, to hold ``T_dis_max``. See ``dT_ref_superheat [K]`` and ``x_ref_cmp_in [-]``.
    * - ``pr_floor_active``
      - GSHP, ASHPB
      - The pressure ratio was raised to the floor ``PR_cycle_min`` and the cycle solved there.
    * - ``indoor_heat_direction_valid``
      - ASHP, GSHP
      - The indoor air receives heat in heating and gives it up in cooling (with a wet coil: sensible plus latent, net of the fan heat). ``False`` makes ``cop_sys [-]`` NaN.
    * - ``ou_fan_flow_min_limit``
      - ASHP, ASHPB
      - The outdoor fan runs at its smallest airflow (ASHPB: ``dV_fan_a_min``).
    * - ``ou_fan_flow_max_limit``
      - ASHP, ASHPB
      - The outdoor fan runs at its largest airflow (ASHPB: ``dV_fan_a_max``).
    * - ``iu_fan_flow_min_limit``
      - ASHP, GSHP
      - The indoor fan runs at its smallest airflow.
    * - ``iu_fan_flow_max_limit``
      - ASHP, GSHP
      - The indoor fan runs at its largest airflow.

Request, capacity and part load
===============================

What was asked for, what was delivered, and how a request outside the modulation range was answered.
``runtime_fraction [-]`` (boiler dynamic steps) tells a time-averaged row from a continuous one.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``Q_request [W]``
      - all
      - The duty asked for, with the sign it was given (``Q_r_iu``: negative heating, positive cooling; boilers: positive), on every row. For ASHP and GSHP it is refrigerant-side coil heat, the basis of ``Q_ref_iu [W]``: in cooling the coil's total heat (sensible plus latent with a wet coil), before the indoor fan's heat -- not the net heat the room receives (ASHP: ``Q_room_sensible [W]``). An ASHP asked with ``request_basis="sensible"`` is the exception: the request is then that net sensible heat, and the row says so (``request_basis``). A boiler's ``analyze_steady``: the ``Q_ref_tank`` argument. A boiler's dynamic step: ``hp_capacity`` when the thermostat called the compressor during the step (whether it ran or failed), 0 when it did not; the duty asked for over the whole step is ``Q_request [W]`` times ``runtime_fraction [-]``. On a ``"max"`` row compare it with the heat delivered (``Q_ref_iu [W]``, ``Q_ref_tank [W]``; ``Q_room_sensible [W]`` where ``request_basis`` is ``"sensible"``) for the shortfall.
    * - ``Q_unmet [W]``
      - ASHP, GSHP
      - Part of the request not delivered, ≥ 0, on the basis of ``Q_request [W]`` (refrigerant-side coil heat, ``Q_request`` less ``Q_ref_iu``; with ``request_basis == "sensible"`` the room's net sensible heat, ``Q_request`` less ``Q_room_sensible``, zero within the tolerance the request is matched to, 1e-4 of it). Sum it times the time step for a schedule's unmet energy.
    * - ``request_basis``
      - ASHP
      - What ``Q_request [W]`` and ``Q_unmet [W]`` are: ``"total"`` (default), refrigerant-side heat of the indoor coil, or ``"sensible"``, the net sensible heat of the room air, as the ``request_basis`` argument of ``analyze_steady`` / ``analyze_dynamic`` asked. Every other key means the same on either basis: ``Q_ref_iu [W]``, ``Q_max [W]`` and ``Q_min [W]`` are coil heat. On every row, off ones included.
    * - ``request_solves [-]``
      - ASHP with ``request_basis="sensible"``
      - Only on a row asked with ``request_basis="sensible"`` (a run on that basis has the column, a total-basis row or run does not): the number of total-basis solves the search of the request took, an integer -- what the row cost, in solves of the default basis. 0 for a zero request, which is not searched; otherwise 1 to 12, the search's budget. A row short of its request away from the ceiling (``Q_unmet [W]`` above zero, ``capacity_clamped`` not ``"max"``) that took all twelve is one no duty tried had the request for (:ref:`ASHP sensible load example <ashp-sensible-request>`).
    * - ``Q_max [W]``
      - all
      - On a ``"max"`` row, the duty delivered (the ceiling); in a boiler's dynamic step the running machine's, not the step average (``Q_ref_tank [W]`` is ``Q_max [W]`` times ``runtime_fraction [-]``). NaN on every other row.
    * - ``Q_min [W]``
      - ASHP, GSHP, ASHPB (s), GSHPB (s), WSHPB (s)
      - On a ``"min"`` row -- the unit off because the compressor at its minimum speed delivers more than the request (``failure_reason == "compressor_min_speed"``) -- the least of those deliveries the request's search found, a magnitude. A diagnostic, not a threshold: the decision is the search's, request by request. With frost (ASHP, ASHPB) the mean it delivers over frosting and defrost. NaN otherwise.
    * - ``PLR_request [-]``
      - ASHPB (s)
      - Requested duty over ``hp_capacity``, on every row.
    * - ``PLR_delivered [-]``
      - ASHPB (s)
      - Delivered duty over ``hp_capacity`` (0 on an off or failed row).
    * - ``runtime_fraction [-]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Share of the step the tank thermostat kept the compressor on (boiler dynamic steps). Heat, flow and power of such a row are means over the whole step; temperatures, pressures and speed are those of the running machine.
    * - ``hp_starts [-]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Number of compressor starts inside the step (boiler dynamic steps).
    * - ``hp_stop_reason``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - ``"condensing_limit"`` on a step in which the compressor envelope stopped the run, or kept it at the duty that holds the water around the coil at the envelope stop, while the thermostat called (or a minimum run time held it): the tank temperature at which the nameplate duty would condense above ``T_cond_max``. It is a normal end of the run, not a failure (``failure_reason`` stays ``"none"``); the row's heat and power are the step means. ``"boiling_limit"`` when the 100 °C cut-out did so. ``None`` on every other step.
    * - ``reduced_duty_fraction [-]``
      - ASHPB (d), GSHPB (d), WSHPB (d) with ``condensing_limit_control="reduce_duty"``
      - Only on the rows of a boiler built with ``condensing_limit_control="reduce_duty"``: the part of the step the compressor ran at reduced duty on the condensing limit, past the tank temperature at which the nameplate duty condenses on ``T_cond_max`` (part of ``runtime_fraction [-]``; 0 on a step that did not). Such a step has ``capacity_clamped == "max"`` and ``capacity_binding == "condensing_temperature"``; its rates are the means of the full-duty and the reduced stretch, its temperatures, pressures and speed those of the stretch that ran longer.
    * - ``reduced_duty_withheld``
      - ASHPB (d), GSHPB (d), WSHPB (d) with ``condensing_limit_control="reduce_duty"``
      - Only on the rows of a boiler built with ``condensing_limit_control="reduce_duty"``. Reduced-duty charging applies where the condensing limit governs the whole stretch from the nameplate cut-out to the charging limit; that is checked once per source state, with three cycles (:ref:`reduced-duty charging <reduced-duty-charging>`). Where the condensing limit does not govern the whole stretch, the step is solved exactly as ``"stop"`` solves it. On the rows in which the nameplate cut-out then acted (``hp_stop_reason == "condensing_limit"``), this key names what withheld the charging:

        - the ``capacity_binding`` of the cycle that was held below the limit's duty, for example ``"source_fluid_freezing"``, ``"pressure_ratio"``, ``"outdoor_coil"``, ``"discharge_temperature"`` or ``"compressor"`` (the speed ceiling);
        - the ``failure_reason`` of the cycle that did not run, for example ``"source_fluid_freezing"`` or ``"discharge_temp_above_max"``;
        - ``"no_smaller_duty"`` where no continuous duty below the nameplate runs;
        - ``"cycle"`` where there is no name to give, in two cases. In the first, the stretch had qualified, but a cycle of the step itself had no operating point, missed the duty its stretch was integrated with by more than 0.1 % (less or more), or named another limit as holding it. In the second, a cycle of the check did not run and named no ``failure_reason``, or had ``"cycle"`` as its ``capacity_binding``. The value does not say which of these it was, nor which limit. Where it comes from the step's own cycle, which steps carry it depends on where their cycles land, so the charge can then depend on the step size.

        ``None`` on every other row, a stop at the boiling point (``hp_stop_reason == "boiling_limit"``) included.

Heat rates
==========

``Q_ref_*`` are refrigerant-side duties named by *where* the heat exchanger is, always ≥ 0: in heating the
indoor unit or tank is the condenser, in cooling the indoor unit is the evaporator. Stream keys
(``Q_a_*``, ``Q_tank_w_*``, ``Q_mix_*``) are enthalpy flows ``ṁ c (T − T0)`` counted from the row's
reference temperature ``T0`` and can be negative; only their differences are heat rates.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``Q_ref_iu [W]``
      - ASHP, GSHP
      - Indoor-coil duty on the refrigerant side, before indoor-fan heat: heat delivered in heating, heat removed in cooling. All sensible for a dry coil; with ``RH_room`` given (ASHP) the sum of ``Q_iu_sensible [W]`` and ``Q_iu_latent [W]``.
    * - ``Q_ref_ou [W]``
      - ASHP, ASHPB
      - Outdoor-coil duty: heat absorbed from outdoor air in heating (and by the boiler), rejected to it in cooling. On a frosting row the net mean, what the defrost gives back to the coil taken off: the delivered heat less ``E_cmp − Q_cmp_loss``, which is less than ``m_dot_ref`` times the enthalpy difference across the evaporator (:doc:`/concepts/shared/frost`).
    * - ``Q_ref_tank [W]``
      - ASHPB, GSHPB, WSHPB
      - Heat the condenser delivers to the tank water.
    * - ``Q_ref_ground [W]``
      - GSHP, GSHPB
      - Duty of the heat exchanger between refrigerant and ground-loop fluid: absorbed in heating, rejected in cooling.
    * - ``Q_ref_water [W]``
      - WSHPB
      - Duty of the evaporator on the source-water loop: WSHPB's counterpart of ``Q_ref_ground [W]``, named by location like every heat duty.
    * - ``Q_bhe [W]``
      - GSHP, GSHPB, WSHPB
      - Heat taken from the ground (or source water) by the loop: positive when extracted, negative when rejected in cooling. Differs from ``Q_ref_ground``/``Q_ref_water`` by the pump heat ``E_pmp``.
    * - ``Q_ou_a [W]``
      - ASHPB
      - Heat the outdoor air gives up across the coil (air-side counterpart of ``Q_ref_ou``).
    * - ``Q_ou_sensible [W]``
      - ASHP, ASHPB
      - Sensible heat across the outdoor coil, air side, before the outdoor fan: air heat capacity rate times ``|T_ou_a_in − T_ou_a_mid|``, ≥ 0. In heating the outdoor air's sensible heat; in cooling (ASHP) the heat the condenser rejects, all of the coil heat. 0 on an off row.
    * - ``Q_ou_latent [W]``
      - ASHP, ASHPB
      - Latent heat of the water vapour the outdoor coil takes out of the outdoor air in heating: ``m_dot_ou_condensate [kg/s]`` times the latent heat at the evaporating temperature (sublimation below the triple point of water, 0.01 °C). 0 for a dry coil (the coil above the outdoor air's dew point, ``outdoor_wet_coil=False``) and in cooling. ``Q_ou_sensible + Q_ou_latent`` equals ``Q_ref_ou [W]`` within the coil solver's tolerance (1e-5 of the duty).
    * - ``Q_a_iu_in [W]``
      - ASHP, GSHP
      - Enthalpy flow of the air entering the indoor unit, from ``T0``.
    * - ``Q_a_iu_out [W]``
      - ASHP, GSHP
      - Enthalpy flow of the dry air leaving the indoor unit (after the fan), from ``T0``. ``Q_a_iu_out − Q_a_iu_in`` is the sensible heat the room receives (negative in cooling): the coil's sensible heat with the indoor fan's heat counted, ``∓Q_room_sensible``. With a wet coil the latent heat ``Q_iu_latent`` is not in it.
    * - ``Q_iu_sensible [W]``
      - ASHP
      - Sensible heat across the indoor coil, air side, before the indoor fan: air heat capacity rate times ``|T_iu_a_in − T_iu_a_mid|``, ≥ 0. All of the coil heat for a dry coil and in heating.
    * - ``Q_iu_latent [W]``
      - ASHP
      - Latent heat the indoor coil takes from the room air in cooling: ``m_dot_iu_condensate [kg/s]`` times the latent heat of water at the evaporating temperature. 0 unless ``RH_room`` is given and the coil is below the room air's dew point. ``Q_iu_sensible + Q_iu_latent`` equals ``Q_ref_iu [W]`` within the coil solver's tolerance (1e-5 of the duty).
    * - ``Q_room_sensible [W]``
      - ASHP
      - Net sensible heat the room air gives up in cooling (``Q_iu_sensible − E_iu_fan``) or receives in heating (``Q_iu_sensible + E_iu_fan``): the coil's sensible heat with the indoor fan's heat counted, the magnitude of ``Q_a_iu_out − Q_a_iu_in``. Negative in cooling where the fan heat exceeds the coil's sensible cooling. This, not ``Q_ref_iu [W]``, is the sensible load a zone model takes off its air node; the moisture it loses is ``m_dot_iu_condensate [kg/s]``. With ``request_basis="sensible"`` it is what the request is matched with (:ref:`ASHP sensible load example <ashp-sensible-request>`).
    * - ``Q_tank_loss [W]``
      - ASHPB, GSHPB, WSHPB
      - Heat lost through the tank wall to its surroundings (``T_sur``); 0 in ``analyze_steady``.
    * - ``Q_tank_w_in [W]``
      - ASHPB
      - Enthalpy flow of the make-up water entering the tank, from ``T0``.
    * - ``Q_tank_w_out [W]``
      - ASHPB, GSHPB (d), WSHPB (d)
      - Enthalpy flow of the hot water leaving the tank, from ``T0``.
    * - ``Q_mix_sup_w_in [W]``
      - ASHPB
      - Enthalpy flow of the mains water entering the mixing valve, from ``T0``.
    * - ``Q_mix_w_out [W]``
      - ASHPB
      - Enthalpy flow of the mixed water delivered to the tap, from ``T0``; 0 when nothing is drawn.
    * - ``Q_dhw_request [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Hot-water heat the step was asked for: scheduled draw at the set point ``T_mix_w_out``, counted from the mains temperature.
    * - ``Q_dhw_unmet [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Part of ``Q_dhw_request`` not delivered, ≥ 0 (water left below the set point, or a level-varying tank cut the draw).

Electrical power and COP
========================

All ``E_*`` are electrical input, ≥ 0, and 0 on an off row. COPs are NaN on an off or failed row, never 0.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``E_cmp [W]``
      - all
      - Compressor electrical input, ``ṁ (h_2s − h_1) / eta_ov`` (the inverter input, drive loss included; on a frosting row, the mean including that loss).
    * - ``Q_cmp_loss [W]``
      - all
      - Heat the compressor shell gives off, ``f_loss × E_cmp``: the electrical input less the gas's enthalpy rise ``ṁ (h_2 − h_1)`` on the running cycle (on a frosting row, ``f_loss`` times that row's ``E_cmp``). Zero on an off row.
    * - ``E_cmp_ref [W]``
      - GSHP
      - Work the compressor does on the refrigerant, ``ṁ (h_cmp_out − h_cmp_in)``.
    * - ``E_cmp_loss [W]``
      - GSHP
      - ``E_cmp − E_cmp_ref``: the shell heat loss (``Q_cmp_loss [W]``).
    * - ``E_ou_fan [W]``
      - ASHP, ASHPB
      - Outdoor-fan electrical input.
    * - ``E_iu_fan [W]``
      - ASHP, GSHP
      - Indoor-fan electrical input. Its heat is in the air leaving the indoor unit.
    * - ``E_pmp [W]``
      - GSHP, GSHPB, WSHPB
      - Source-loop pump electrical input. It warms the loop fluid.
    * - ``E_cmp_plus_pmp [W]``
      - GSHP, GSHPB
      - ``E_cmp + E_pmp``.
    * - ``E_tot [W]``
      - all
      - Whole electrical input of the row: compressor plus the family's fans or pump (and subsystem loads in composed variants).
    * - ``cop_ref [-]``
      - all
      - Refrigerant-side COP: the delivered duty (``Q_ref_iu`` or ``Q_ref_tank``) over ``E_cmp``.
    * - ``cop_sys [-]``
      - all
      - System COP. Boilers: ``Q_ref_tank / E_tot``. ASHP, GSHP: heat the room air receives or gives up, ``|Q_a_iu_out − Q_a_iu_in|``, over ``E_tot`` (indoor-fan heat counted once, on the air). ASHP with a wet coil: ``Q_room_sensible + Q_iu_latent`` over ``E_tot``.

Frost and defrost (ASHP, ASHPB)
===============================

Present on every ASHP and ASHPB row; neutral (0 or 1) in cooling, above the frosting limit and with ``defrost=False``. In an ASHPB dynamic frame ``E_defrost``, ``Q_defrost`` and the two frost-free rates are step averages like the other rates. See :doc:`/concepts/shared/frost`.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``defrost_fraction [-]``
      - ASHP, ASHPB
      - Fraction of the compressor's runtime spent defrosting.
    * - ``frost_capacity_factor [-]``
      - ASHP, ASHPB
      - Heating-capacity multiplier of the frosted coil, defrost time included; 1 without frost.
    * - ``frost_power_factor [-]``
      - ASHP, ASHPB
      - Input-power multiplier of the frosted coil; 1 without frost.
    * - ``E_defrost [W]``
      - ASHP, ASHPB
      - Mean compressor power spent defrosting (part of ``E_cmp``).
    * - ``Q_defrost [W]``
      - ASHP, ASHPB
      - Mean heat a reverse-cycle defrost takes from the room (ASHP) or from the tank water (ASHPB).
    * - ``Q_ref_iu_frost_free [W]``
      - ASHP
      - Indoor-coil duty of the frost-free cycle the row was solved at.
    * - ``Q_ref_tank_frost_free [W]``
      - ASHPB
      - Condenser duty of the frost-free cycle the row was solved at; equal to ``Q_ref_tank [W]`` without frost.
    * - ``E_tot_frost_free [W]``
      - ASHP, ASHPB
      - Electrical input of that frost-free cycle.
    * - ``RH_out [-]``
      - ASHP, ASHPB
      - Outdoor relative humidity the frost correction used (fraction); NaN where no correction applies.
    * - ``T_frost_coil [°C]``
      - ASHP, ASHPB
      - Outdoor-coil temperature the frost correction was evaluated at: the row's own ``T_ref_evap_sat [°C]`` by default (``DefrostModel(coil_temperature="evaporating")``), ``0.82 T0 − 8.589`` with ``coil_temperature="correlation"``. NaN where no correction was evaluated (off, failed, cooling, ``defrost=False``).

Compressor and cycle
====================

Values of the running machine. On an off row speeds and flows are 0 and efficiencies NaN.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``cmp_rpm [rpm]``
      - all
      - Compressor speed (``cmp_rpm [rpm] / 60`` in revolutions per second, the unit of ``rps_min`` and ``rps_max``).
    * - ``n_star [-]``
      - all
      - Compressor speed over the rated speed ``rps_rated``.
    * - ``pr_cmp [-]``
      - all
      - Compressor pressure ratio, discharge over suction pressure.
    * - ``eta_v [-]``
      - all
      - Volumetric efficiency at this point, ``ṁ / (ρ_1 V N)``; it may exceed one.
    * - ``eta_ov [-]``
      - all
      - Overall efficiency at this point, ``ṁ (h_2s − h_1) / E_cmp``, with ``E_cmp [W]`` the inverter input.
    * - ``f_loss [-]``
      - all
      - Heat-loss share at this point, ``Q_cmp_loss / E_cmp``: the share of the electrical input that leaves the shell instead of reaching the gas.
    * - ``m_dot_ref [kg/s]``
      - all
      - Refrigerant mass flow.
    * - ``rho_ref_cmp_in [kg/m3]``
      - all
      - Refrigerant density at the compressor suction.
    * - ``dT_ref_superheat [K]``
      - all
      - Suction superheat the cycle ran at: the set value, capped by the evaporator approach, or reduced by the discharge control. 0 with wet suction.
    * - ``x_ref_cmp_in [-]``
      - all
      - Suction vapour quality: 1 for dry suction, below 1 (down to ``x_suction_min``) when the discharge control uses wet suction.

Air side
========

``T0`` is the reference (dead-state) temperature of the row, from which the enthalpy and exergy flows are
counted. It is also the outdoor air at the outdoor coil of ASHP and ASHPB and around the collector or PV array
of a solar or battery variant. On GSHP, GSHPB and WSHPB without such a subsystem it does not change ``cop_sys``
or ``E_tot``.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``T0 [°C]``
      - all
      - ``T0`` given for the row: the reference temperature of the enthalpy and exergy flows, and the outdoor air at an outdoor coil (ASHP, ASHPB) or a solar collector or PV array.
    * - ``T_a_room [°C]``
      - ASHP, GSHP
      - Room air temperature given for the row.
    * - ``RH_room [-]``
      - ASHP
      - Room relative humidity the wet indoor coil was solved with (fraction): the ``RH_room`` given for a cooling row. NaN where none applies (not given, heating, a row not asked to cool).
    * - ``w_iu_a_in [kg/kg]``
      - ASHP
      - Humidity ratio of the air entering the indoor coil [kg water per kg dry air]: room air at ``T_a_room`` and ``RH_room``, one standard atmosphere. NaN without ``RH_room [-]``.
    * - ``w_iu_a_out [kg/kg]``
      - ASHP
      - Humidity ratio of the air leaving the indoor coil, and the unit (the fan does not change it): the supply air's. Equal to ``w_iu_a_in`` where the coil is dry or the unit off; NaN without ``RH_room [-]``.
    * - ``SHR_iu [-]``
      - ASHP
      - Sensible heat ratio of the indoor coil, ``Q_iu_sensible / (Q_iu_sensible + Q_iu_latent)``: 1 for a dry coil and in heating, below 1 where the coil condenses water, NaN on an off row. The coil's own ratio (gross); a catalogue's is usually net of the fan heat.
    * - ``m_dot_iu_condensate [kg/s]``
      - ASHP
      - Water the indoor coil condenses out of the room air: the air's dry mass flow times ``w_iu_a_in − w_iu_a_out``. 0 for a dry coil.
    * - ``w_ou_a_in [kg/kg]``
      - ASHP, ASHPB
      - Humidity ratio of the outdoor air entering the outdoor coil [kg water per kg dry air]: ``T0`` and the outdoor relative humidity (``RH_out``, else the frost model's, else 0.84), one standard atmosphere. NaN where the outdoor coil is not an evaporator (ASHP cooling, an ASHP row not asked to heat).
    * - ``w_ou_a_out [kg/kg]``
      - ASHP, ASHPB
      - Humidity ratio of the air leaving the outdoor coil, and the unit: at most saturated at ``T_ou_a_mid``. Equal to ``w_ou_a_in`` where the coil is dry or the unit off; NaN where ``w_ou_a_in`` is.
    * - ``m_dot_ou_condensate [kg/s]``
      - ASHP, ASHPB
      - Water the outdoor coil takes out of the outdoor air in heating, as condensate above 0.01 °C and as frost below: the air's dry mass flow times ``w_ou_a_in − w_ou_a_out`` (a mean over a frost cycle). 0 for a dry coil. The frost layer itself, and the defrost that melts it, are the frost model's (:mod:`tmhp.defrost`).
    * - ``T_ou_a_in [°C]``
      - ASHP, ASHPB
      - Air entering the outdoor coil (equals ``T0``).
    * - ``T_ou_a_mid [°C]``
      - ASHP, ASHPB
      - Air leaving the outdoor coil, before the fan.
    * - ``T_ou_a_out [°C]``
      - ASHP, ASHPB
      - Air leaving the outdoor unit, fan heat included.
    * - ``T_iu_a_in [°C]``
      - ASHP, GSHP
      - Air entering the indoor coil (equals ``T_a_room``).
    * - ``T_iu_a_mid [°C]``
      - ASHP, GSHP
      - Air leaving the indoor coil, before the fan.
    * - ``T_iu_a_out [°C]``
      - ASHP, GSHP
      - Supply air, fan heat included.
    * - ``dV_ou_a [m3/s]``
      - ASHP, ASHPB
      - Outdoor airflow, a volume at the coil inlet temperature. On a frosting row it is scaled with ``Q_ref_ou [W]``, so that ``T_ou_a_mid`` stays that of the frost-free coil.
    * - ``dV_iu_a [m3/s]``
      - ASHP, GSHP
      - Indoor airflow, a volume at the coil inlet temperature.
    * - ``v_ou_a [m/s]``
      - ASHP, ASHPB
      - Face velocity at the outdoor coil.
    * - ``v_iu_a [m/s]``
      - ASHP, GSHP
      - Face velocity at the indoor coil.
    * - ``UA_ou [W/K]``
      - ASHPB (s)
      - Outdoor-coil conductance at this airflow.
    * - ``NTU_ou [-]``
      - ASHPB (s)
      - Outdoor-coil number of transfer units at this airflow.
    * - ``epsilon_ou [-]``
      - ASHPB (s)
      - Outdoor-coil effectiveness.
    * - ``UA_iu_rated [W/K]``
      - GSHP
      - Rated indoor-coil conductance of the machine (echo of the model value).
    * - ``indoor_approach [K]``
      - GSHP
      - Temperature difference between room air and refrigerant saturation the indoor coil ran at.
    * - ``Q_iu_HX_available [W]``
      - GSHP
      - Heat the indoor coil transfers at the solved approach (running machine).
    * - ``Q_iu_ref_required [W]``
      - GSHP
      - Refrigerant duty the indoor coil has to carry (running machine). A requirement of the solved cycle, not the caller's request (that is ``Q_request [W]``).
    * - ``iu_hx_capacity_margin [W]``
      - GSHP
      - Available minus required indoor-coil heat at the solved airflow; 0 when balanced.
    * - ``iu_hx_min_flow_margin [W]``
      - GSHP
      - The same margin at the smallest indoor airflow.
    * - ``iu_hx_max_flow_margin [W]``
      - GSHP
      - The same margin at the largest indoor airflow.

Ground and source-water loop
============================

The loop fluid is named from the borehole's side: ``T_bhe_f_in`` *enters the borehole*, i.e. leaves the heat
pump (the coldest fluid in heating); ``T_bhe_f_out`` leaves the borehole and enters the heat pump. WSHPB
reuses these names for its source-water coil.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``Ts [°C]``
      - GSHP, GSHPB, WSHPB
      - Undisturbed ground temperature (WSHPB: source-water temperature) of the model or step.
    * - ``T_bhe [°C]``
      - GSHP, GSHPB, WSHPB
      - Borehole-wall temperature. Dynamic: the ground response to the load history. ``analyze_steady`` without ``T_bhe_wall``: the wall temperature that returns fluid at the given source temperature, back-calculated from the load, not a ground response. WSHPB: the source-water temperature.
    * - ``T_bhe_f [°C]``
      - GSHP, GSHPB, WSHPB
      - Mean loop-fluid temperature, ``(T_bhe_f_in + T_bhe_f_out) / 2``.
    * - ``T_bhe_f_in [°C]``
      - GSHP, GSHPB, WSHPB
      - Fluid entering the borehole = leaving the heat pump: the temperature the freezing limit of the loop liquid applies to. Step mean in a dynamic boiler row.
    * - ``T_bhe_f_out [°C]``
      - GSHP, GSHPB, WSHPB
      - Fluid leaving the borehole = entering the heat pump.
    * - ``T_bhe_f_running [°C]``
      - GSHPB (d), WSHPB (d)
      - Mean loop-fluid temperature while the compressor runs (NaN on a step without a run).
    * - ``T_bhe_f_in_running [°C]``
      - GSHPB (d), WSHPB (d)
      - Fluid leaving the heat pump while the compressor runs: the coldest loop temperature of the step.
    * - ``T_bhe_f_out_running [°C]``
      - GSHPB (d), WSHPB (d)
      - Fluid entering the heat pump while the compressor runs: what the step's cycle was solved against.
    * - ``T_bhe_wall [°C]``
      - GSHP (s)
      - Echo of the ``T_bhe_wall`` argument; NaN when it was not given.
    * - ``dV_bhe_f [m3/s]``
      - GSHP, GSHPB, WSHPB
      - Loop volume flow (total, all boreholes).
    * - ``ground_flow [m3/s]``
      - GSHP, GSHPB
      - Loop volume flow as the ground-flow controller set it.
    * - ``ground_flow_ratio``
      - GSHP, GSHPB
      - Loop flow over the normalization flow ``ground_flow_ref_lpm``. When the unit
        is off: NaN when the coupled ground-flow solve
        (:doc:`/concepts/shared/ground-flow`) finds no flow that runs the requested
        point; 0 otherwise, also when the solve finds one and a limit checked after
        it (the loop-liquid freezing limit, for example) turns the unit off. The
        coupled solve runs for a prescribed ``ground_flow_lpm`` and whenever the
        loop leaves its default: ``optimal_power`` control, variable UA or
        borehole resistance, the hydraulic pump or a pump map, ``dp_aux_ref``
        above zero, or a constant flow other than ``ground_flow_ref_lpm``.
    * - ``ground_flow_control``
      - GSHP, GSHPB
      - ``"constant"`` or ``"optimal_power"``: how the loop flow was chosen.
    * - ``ground_flow_at_min``
      - GSHP, GSHPB
      - The loop flow sits on its lower limit.
    * - ``ground_flow_at_max``
      - GSHP, GSHPB
      - The loop flow sits on its upper limit.
    * - ``m_dot_borehole [kg/s]``
      - GSHP, GSHPB
      - Mass flow through one borehole.
    * - ``R_b_eff [mK/W]``
      - GSHP, GSHPB
      - Borehole thermal resistance used at this flow.
    * - ``UA_ground [W/K]``
      - GSHP, GSHPB
      - Conductance of the fluid-to-refrigerant heat exchanger at this flow.
    * - ``UA_ground_rated [W/K]``
      - GSHP
      - Its rated value (echo of the model value).
    * - ``ground_approach [K]``
      - GSHP; GSHPB (s) with ``ground_flow_control="optimal_power"``
      - Temperature difference between the loop fluid and the refrigerant saturation the ground-side heat exchanger ran at.
    * - ``ground_balance``
      - GSHP
      - ``"equality"`` when the ground-side heat exchanger carries exactly the duty; ``"slack_floor"`` when the pressure-ratio floor leaves it oversized.
    * - ``Q_HX_available [W]``
      - GSHP, GSHPB
      - Heat the ground-side heat exchanger transfers at the solved approach (running machine).
    * - ``Q_ref_required [W]``
      - GSHP, GSHPB
      - Refrigerant duty it has to carry (running machine): the source-side heat the solved cycle needs, not the caller's request (that is ``Q_request [W]``).
    * - ``hx_capacity_margin [W]``
      - GSHP, GSHPB
      - ``Q_HX_available − Q_ref_required``; 0 when balanced.
    * - ``hx_capacity_ratio``
      - GSHP, GSHPB
      - ``Q_HX_available / Q_ref_required``; NaN when off.
    * - ``hx_feasible``
      - GSHP, GSHPB
      - The ground-side heat exchanger balance closed (margin within tolerance).
    * - ``source_hx_residual [W]``
      - GSHP, GSHPB, WSHPB
      - Closure residual of the source-side heat exchanger (ground loop, source water): the refrigerant duty minus the heat the exchanger carries at the solved approach, ≈ 0 on a solved point (GSHP in cooling: the ground-side condenser). The pair of ``tank_hx_residual [W]``.
    * - ``pump_speed_ratio``
      - GSHP, GSHPB
      - The pump map's speed fraction at the operating point (``pump_map``, with the
        hydraulic pump model); NaN for a running unit without a pump map. When the
        unit is off: 0, except when the coupled ground-flow solve finds no flow that
        runs the requested point: then the value of the diagnostic row it reports
        (NaN, 0 or a speed fraction).
    * - ``pump_efficiency``
      - GSHP, GSHPB
      - Pump efficiency used; NaN when off.
    * - ``ground_pressure_drop [Pa]``
      - GSHP, GSHPB
      - Loop pressure drop; NaN unless the hydraulic pump model is on.
    * - ``ground_pressure_drop_bhe [Pa]``
      - GSHP, GSHPB
      - Its borehole part.
    * - ``ground_pressure_drop_aux [Pa]``
      - GSHP, GSHPB
      - Its part outside the boreholes (``dp_aux_ref``).
    * - ``ground_pressure_drop_total [Pa]``
      - GSHP, GSHPB
      - Same value as ``ground_pressure_drop [Pa]``.
    * - ``approach_solver_success``
      - GSHP, GSHPB
      - The coupled ground-flow solve found the ground approach (``False`` when that solver is not used).
    * - ``approach_at_bound``
      - GSHP, GSHPB
      - The solved ground approach sits on a bound of its search band.
    * - ``flow_optimizer_success``
      - GSHP, GSHPB
      - The flow optimiser of ``ground_flow_control="optimal_power"`` succeeded (``False`` otherwise).
    * - ``flow_optimizer_nfev``
      - GSHP, GSHPB
      - Number of flow candidates it evaluated.
    * - ``flow_bound_active``
      - GSHP, GSHPB
      - The optimal flow sits on a flow limit.

Tank and hot water
==================

Boiler families. Flows are step means in a dynamic row. A stream that does not flow reports 0 for its flow, its
enthalpy flow and its exergy flow, and NaN for its temperature (there is no water to have one), in the three
boilers alike: on a step without a draw ``dV_mix_w_out``, ``Q_mix_w_out`` and ``X_mix_w_out`` are 0 and
``T_mix_w_out`` is NaN.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``T_tank_w [°C]``
      - ASHPB, GSHPB, WSHPB
      - Tank water temperature: the argument in ``analyze_steady``, the end-of-step temperature in a dynamic row.
    * - ``T_tank_w_start [°C]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Tank water temperature at the start of the step.
    * - ``T_tank_w_in [°C]``
      - ASHPB, GSHPB, WSHPB
      - Temperature of the make-up water entering the tank: the mains water, or the preheated water of a variant that preheats it (solar thermal).
    * - ``T_sup_w [°C]``
      - ASHPB
      - Mains water temperature, before any preheating; the same as ``T_tank_w_in [°C]`` without one.
    * - ``T_makeup_w [°C]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Mains water temperature of the step, before any preheating: the value of ``T_sup_w_schedule``, or the model's ``T_sup_w`` without one.
    * - ``T_mix_w_out [°C]``
      - ASHPB, GSHPB, WSHPB
      - Temperature of the water delivered by the mixing valve; NaN when nothing is drawn.
    * - ``dV_mix_w_out [m3/s]``
      - ASHPB, GSHPB, WSHPB
      - Mixed hot water delivered to the tap. This and the three flows below are 0 when the water does not flow.
    * - ``dV_mix_sup_w_in [m3/s]``
      - ASHPB, GSHPB, WSHPB
      - Mains water entering the mixing valve.
    * - ``dV_tank_w_out [m3/s]``
      - ASHPB, GSHPB, WSHPB
      - Hot water leaving the tank.
    * - ``dV_tank_w_in [m3/s]``
      - ASHPB, GSHPB, WSHPB
      - Make-up water entering the tank.
    * - ``tank_level [-]``
      - ASHPB (s), GSHPB, WSHPB. ASHPB (d) only with a variable level.
      - Tank fill fraction, 1 = full. In ASHPB dynamic runs, enable
        ``tank_always_full=False`` or ``prevent_simultaneous_flow=True`` to
        include this column.
    * - ``tank_level_start [-]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Tank fill fraction at the start of the step.
    * - ``dT_ref_tank [K]``
      - ASHPB (s), GSHPB, WSHPB
      - Condensing approach the cycle ran at: condensing temperature minus tank temperature.
    * - ``tank_hx_residual [W]``
      - ASHPB (s), GSHPB, WSHPB
      - Imbalance left in the tank heat-exchanger closure; 0 unless it could not be bracketed.
    * - ``UA_tank_hx [W/K]``
      - ASHPB (s)
      - Tank heat-exchanger conductance (echo of the model value).
    * - ``C_w_tank [W/K]``
      - ASHPB (s)
      - Heat-capacity flow of the water pumped through the condenser; NaN for a coil immersed in the tank (no ``m_dot_w``).
    * - ``epsilon_tank_hx [-]``
      - ASHPB (s)
      - Effectiveness of the condenser against that water flow; NaN for an immersed coil.

Time
====

Every dynamic frame carries the time of its rows; the index stays the step number. Row ``i`` covers
``i·dt_s`` to ``(i+1)·dt_s``.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``time [s]``
      - all (d)
      - Start of the step, seconds from the start of the run (``i·dt_s``). A boiler's ``step()`` row carries the ``current_time_s`` it was given.
    * - ``time [h]``
      - all (d)
      - The same in hours.
    * - ``dt [s]``
      - all (d)
      - Length of the step.

Refrigerant state points
========================

Every family reports the same seven points of the cycle, in ``analyze_steady`` and in every dynamic row.
An off or failed row carries NaN. For a zeotropic blend the condenser's dew and bubble points differ by
the glide (R407C: about 4.5 K; R410A: 0.1 K). Every family reports the dew point under
``T_ref_cond_sat_v`` and the bubble point, which the cycle condenses at, under ``T_ref_cond_sat_l``. The
condensing limit ``T_cond_max`` is a dew-point temperature (:mod:`tmhp.compressor_envelope`), and the
condenser-heat exergy (a boiler's ``X_ref_tank [W]``; ``X_ref_iu [W]``, ``X_ref_ou [W]`` or
``X_ref_ground [W]`` of ASHP and GSHP, whichever coil condenses) uses the bubble point. For a pure
refrigerant the two keys are equal. ``T_ref_evap_sat`` is the saturated-vapour (dew) temperature of the
evaporating pressure, the pressure the cycle is fixed at; a blend enters the evaporator colder than that
(``T_ref_exp_out``), by the part of the glide it still has to evaporate through.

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

Exergy
======

Exergy columns are added by post-processing, with the row's ``T0 [°C]`` as the dead state.
``analyze_dynamic`` adds them in every family; ``analyze_steady`` adds them for ASHP only
(``postprocess=True``, the default). ``X_*`` is an exergy flow or the exergy of a heat or power,
``Xc_*`` the exergy consumed in a component, ``X_in_*``/``X_out_*`` what enters and leaves it, and
``X_eff_*`` its exergy efficiency ``1 − Xc / X_in``. Rows without a running cycle carry NaN or 0.
The efficiency of a whole system is that of a period, not of a row: `Exergy efficiency of a period`_.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Where
      - Meaning
    * - ``X_a_iu_in [W]``
      - ASHP, GSHP (d)
      - Flow exergy of the air entering the indoor coil: the thermal exergy of a dry air stream (heat capacity rate times ``(T − T0) − T0 ln(T / T0)``), also with a wet ASHP coil. A moist-air exergy (reference humidity, water vapour, condensate) is not modelled.
    * - ``X_a_iu_mid [W]``
      - ASHP, GSHP (d)
      - Flow exergy of the air leaving the indoor coil, before the fan (thermal part, as ``X_a_iu_in``).
    * - ``X_a_iu_out [W]``
      - ASHP, GSHP (d)
      - Flow exergy of the supply air (thermal part, as ``X_a_iu_in``).
    * - ``X_a_ou_in [W]``
      - ASHP, ASHPB (d)
      - Flow exergy of the air entering the outdoor coil.
    * - ``X_a_ou_mid [W]``
      - ASHP, ASHPB (d)
      - Flow exergy of the air leaving the outdoor coil, before the fan.
    * - ``X_a_ou_out [W]``
      - ASHP, ASHPB (d)
      - Flow exergy of the air leaving the outdoor unit.
    * - ``X_bhe_f_in [W]``
      - GSHP (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the loop fluid entering the borehole (the source-water loop for WSHPB), at ``T_bhe_f_in [°C]``.
    * - ``X_bhe_f_out [W]``
      - GSHP (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the loop fluid leaving the borehole, at ``T_bhe_f_out [°C]``.
    * - ``X_cmp [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy of ``E_cmp [W]`` (electricity is pure exergy: the same number).
    * - ``X_cmp_loss [W]``
      - GSHP (d)
      - Exergy of ``E_cmp_loss [W]`` (electricity is pure exergy: the same number).
    * - ``X_cmp_plus_pmp [W]``
      - GSHP (d), GSHPB (d)
      - Exergy of ``E_cmp_plus_pmp [W]`` (electricity is pure exergy: the same number).
    * - ``X_cmp_ref [W]``
      - GSHP (d)
      - Exergy of ``E_cmp_ref [W]`` (electricity is pure exergy: the same number).
    * - ``X_defrost [W]``
      - ASHP, ASHPB (d)
      - Exergy of ``E_defrost [W]`` (electricity is pure exergy: the same number).
    * - ``X_eff_bhe_hx [-]``
      - GSHP (d)
      - Exergy efficiency of the ground-side heat exchanger.
    * - ``X_eff_cmp [-]``
      - ASHP, GSHP (d), ASHPB (d)
      - Exergy efficiency of the compressor.
    * - ``X_eff_exp [-]``
      - ASHP, GSHP (d), ASHPB (d)
      - Exergy efficiency of the expansion valve.
    * - ``X_eff_iu_fan [-]``
      - ASHP, GSHP (d)
      - Exergy efficiency of the indoor fan.
    * - ``X_eff_iu_hx [-]``
      - ASHP, GSHP (d)
      - Exergy efficiency of the indoor coil. NaN on an ASHP row whose coil removes water (``Q_iu_latent [W]`` > 0): see ``Xc_iu_hx [W]``.
    * - ``X_eff_mix [-]``
      - ASHPB (d)
      - Exergy efficiency of the mixing valve.
    * - ``X_eff_ou_fan [-]``
      - ASHP, ASHPB (d)
      - Exergy efficiency of the outdoor fan.
    * - ``X_eff_ou_hx [-]``
      - ASHP, ASHPB (d)
      - Exergy efficiency of the outdoor coil: ``1 − Xc_ou_hx / (exergy of the refrigerant and the air entering it)``; on a frosting row the compressor work spent at the coil (``Xc_ou_hx [W]``) enters it too.
    * - ``X_eff_pmp [-]``
      - GSHP (d)
      - Exergy efficiency of the source-loop pump.
    * - ``X_eff_ref_tank [-]``
      - ASHPB (d)
      - Exergy efficiency of the tank heat exchanger (condenser).
    * - ``X_eff_tank [-]``
      - ASHPB (d)
      - Exergy efficiency of the tank.
    * - ``X_evap_in [W]``
      - GSHP (d)
      - Flow exergy of the loop fluid entering the heat pump, after the pump.
    * - ``X_feed_w [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of all the mains water taken in, at ``T_makeup_w [°C]``: the tank's make-up, before any preheating, and the cold side of the mixing valve.
    * - ``X_grid_fuel [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy bought: the electricity ``X_tot [W]``, or what the grid supplies of it in a variant with a PV array.
    * - ``X_in_bhe_hx [W]``
      - GSHP (d)
      - Exergy entering the ground-side heat exchanger.
    * - ``X_in_cmp [W]``
      - ASHP, GSHP (d)
      - Exergy entering the compressor.
    * - ``X_in_exp [W]``
      - ASHP, GSHP (d)
      - Exergy entering the expansion valve.
    * - ``X_in_iu_fan [W]``
      - ASHP, GSHP (d)
      - Exergy entering the indoor fan.
    * - ``X_in_iu_hx [W]``
      - ASHP, GSHP (d)
      - Exergy entering the indoor coil.
    * - ``X_in_ou_fan [W]``
      - ASHP
      - Exergy entering the outdoor fan.
    * - ``X_in_ou_hx [W]``
      - ASHP
      - Exergy entering the outdoor coil.
    * - ``X_in_pmp [W]``
      - GSHP (d)
      - Exergy entering the source-loop pump.
    * - ``X_iu_fan [W]``
      - ASHP, GSHP (d)
      - Exergy of ``E_iu_fan [W]`` (electricity is pure exergy: the same number).
    * - ``X_mix_sup_w_in [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the mains water entering the mixing valve.
    * - ``X_mix_w_out [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the mixed water delivered; 0 when nothing is drawn.
    * - ``X_natural_in [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy taken from nature, at least 0: from the ground or the source water, ``X_bhe_f_out − X_bhe_f_in``, and the light a solar variant absorbs. 0 for ASHP and ASHPB: the outdoor air is the dead state.
    * - ``X_ou_fan [W]``
      - ASHP, ASHPB (d)
      - Exergy of ``E_ou_fan [W]`` (electricity is pure exergy: the same number).
    * - ``X_out_bhe_hx [W]``
      - GSHP (d)
      - Exergy leaving the ground-side heat exchanger.
    * - ``X_out_cmp [W]``
      - ASHP, GSHP (d)
      - Exergy leaving the compressor: ``X_ref_cmp_out [W]``, and on a frosting ASHP row the work it spends at the outdoor coil (``Xc_ou_hx [W]``).
    * - ``X_out_exp [W]``
      - ASHP, GSHP (d)
      - Exergy leaving the expansion valve.
    * - ``X_out_iu_fan [W]``
      - ASHP, GSHP (d)
      - Exergy leaving the indoor fan.
    * - ``X_out_iu_hx [W]``
      - ASHP, GSHP (d)
      - Exergy leaving the indoor coil.
    * - ``X_out_ou_fan [W]``
      - ASHP
      - Exergy leaving the outdoor fan.
    * - ``X_out_ou_hx [W]``
      - ASHP
      - Exergy leaving the outdoor coil.
    * - ``X_out_pmp [W]``
      - GSHP (d)
      - Exergy leaving the source-loop pump.
    * - ``X_pmp [W]``
      - GSHP (d), GSHPB (d), WSHPB (d)
      - Exergy of ``E_pmp [W]`` (electricity is pure exergy: the same number).
    * - ``X_ratio_ref_to_tank [-]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - ``X_ref_tank [W]`` over ``X_cmp [W]``: the exergy the refrigerant gives the tank per unit of compressor electricity. Not an efficiency, since what the source gives is not in the denominator. NaN on a step without a run.
    * - ``X_ref_cmp_in [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the refrigerant at the compressor suction.
    * - ``X_ref_cmp_out [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the refrigerant at the compressor discharge.
    * - ``X_ref_exp_in [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the refrigerant at the expansion-valve inlet.
    * - ``X_ref_exp_out [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the refrigerant at the expansion-valve outlet.
    * - ``X_ref_ground [W]``
      - GSHP (d), GSHPB (d)
      - Exergy of the heat ``Q_ref_ground [W]`` at the refrigerant's saturation temperature.
    * - ``X_ref_iu [W]``
      - ASHP, GSHP (d)
      - Exergy of the heat ``Q_ref_iu [W]`` at the refrigerant's saturation temperature.
    * - ``X_ref_ou [W]``
      - ASHP, ASHPB (d)
      - Exergy of the heat ``Q_ref_ou [W]`` at the refrigerant's saturation temperature.
    * - ``X_ref_tank [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy of the heat ``Q_ref_tank [W]`` at the refrigerant's saturation temperature.
    * - ``X_ref_water [W]``
      - WSHPB (d)
      - Exergy of the heat ``Q_ref_water [W]`` at the refrigerant's saturation temperature.
    * - ``X_serv_net [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Net exergy of the service. Boilers: ``X_mix_w_out − X_feed_w``. ASHP, GSHP: what the room air gains, ``X_a_iu_out − X_a_iu_in``, 0 on an off row. Negative where the water or the air ends nearer the dead state than it began.
    * - ``X_tank_loss [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy of the tank's heat loss, at the tank temperature.
    * - ``X_tank_w_in [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the make-up water entering the tank.
    * - ``X_tank_w_out [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Flow exergy of the hot water leaving the tank.
    * - ``X_tot [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy of ``E_tot [W]`` (electricity is pure exergy: the same number).
    * - ``X_tot_frost_free [W]``
      - ASHP, ASHPB (d)
      - Exergy of ``E_tot_frost_free [W]`` (electricity is pure exergy: the same number).
    * - ``Xc_bhe_hx [W]``
      - GSHP (d)
      - Exergy consumed (destroyed) in the ground-side heat exchanger, both streams: the refrigerant from the expansion valve to the compressor inlet (superheating included; the reverse in cooling) and the loop fluid from the pump to the borehole. Not the same control volume as ``Xc_ground [W]``.
    * - ``Xc_cmp [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy consumed (destroyed) in the compressor: its shell loss ``Q_cmp_loss [W]`` and ``T0`` times the entropy gain of the gas. On a frosting row the compressor work that ``m_dot_ref [kg/s]`` does not carry is in ``Xc_ou_hx [W]``.
    * - ``Xc_exp [W]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy consumed (destroyed) in the expansion valve.
    * - ``Xc_ground [W]``
      - GSHPB (d)
      - Exergy consumed (destroyed) between the loop fluid and the evaporating refrigerant: the fluid's exergy drop across the evaporator minus ``X_ref_ground [W]`` (the heat's exergy at the evaporating temperature). The suction superheating is not in it, so it differs from GSHP's ``Xc_bhe_hx [W]`` (by about 1 % at the default machine).
    * - ``Xc_iu_fan [W]``
      - ASHP, GSHP (d)
      - Exergy consumed (destroyed) in the indoor fan.
    * - ``Xc_iu_hx [W]``
      - ASHP, GSHP (d)
      - Exergy consumed (destroyed) in the indoor coil. NaN on an ASHP row whose coil removes water (``Q_iu_latent [W]`` > 0): the refrigerant side carries the latent heat and the air side only the thermal exergy of dry air, so ``X_in_iu_hx − X_out_iu_hx`` is not the coil's destruction there.
    * - ``Xc_mix [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy consumed (destroyed) in the mixing valve.
    * - ``Xc_ou_fan [W]``
      - ASHP, ASHPB (d)
      - Exergy consumed (destroyed) in the outdoor fan.
    * - ``Xc_ou_hx [W]``
      - ASHP, ASHPB (d)
      - Exergy consumed (destroyed) in the outdoor coil: refrigerant and outdoor air in, minus refrigerant and air (before the fan) out. On a frosting row it includes the compressor work that frost and defrost take, ``E_cmp − Q_cmp_loss − m_dot_ref (h_ref_cmp_out − h_ref_cmp_in)`` (:doc:`/concepts/shared/frost`).
    * - ``Xc_pmp [W]``
      - GSHP (d), GSHPB (d), WSHPB (d)
      - Exergy consumed (destroyed) in the source-loop pump.
    * - ``Xc_ref_tank [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy consumed (destroyed) in the tank heat exchanger (condenser).
    * - ``Xc_tank [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Exergy consumed (destroyed) in the tank, with that of its heat loss (``X_tank_loss [W]``).
    * - ``Xc_water [W]``
      - WSHPB (d)
      - ``Xc_ground [W]`` of the source-water evaporator (named by location): the water's exergy drop across it minus ``X_ref_water [W]``.
    * - ``Xst_tank [W]``
      - ASHPB (d), GSHPB (d), WSHPB (d)
      - Change of the exergy of the tank water, ``C·L·[(T − T0) − T0·ln(T / T0)]`` at the end of the step less that at its start, over ``dt [s]``. ``C`` is the heat capacity of the full tank and ``L`` its level; both ends take the row's ``T0 [°C]``. A multi-node tank is the sum over its nodes. 0 on every row of a table given to ``postprocess_exergy`` without ``dt [s]``, ``T_tank_w_start [°C]`` and ``tank_level_start [-]``.
    * - ``x_ref_cmp_in [J/kg]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Specific flow exergy of the refrigerant at the compressor suction.
    * - ``x_ref_cmp_out [J/kg]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Specific flow exergy of the refrigerant at the compressor discharge.
    * - ``x_ref_exp_in [J/kg]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Specific flow exergy of the refrigerant at the expansion-valve inlet.
    * - ``x_ref_exp_out [J/kg]``
      - ASHP, GSHP (d), ASHPB (d), GSHPB (d), WSHPB (d)
      - Specific flow exergy of the refrigerant at the expansion-valve outlet.

.. _exergy-of-a-period:

Exergy efficiency of a period
-----------------------------

A tank or a battery stores exergy, so a row can deliver more exergy than it
takes in, or none of it. The exergy efficiency of a system therefore belongs
to a period, and the results have no column for it.
`enex-analysis-engine <https://github.com/bet-lab/enex-analysis-engine>`__
computes it: ``period_exergy_efficiency`` of its module
``enex_analysis.exergy_efficiency`` takes a dynamic result, or consecutive
rows of one, and reads ``dt [s]`` and these columns. They are step means and
finite on every row.

.. list-table::
    :header-rows: 1
    :widths: 20 45 35

    * - Column
      - Boilers
      - ASHP and GSHP
    * - ``X_serv_net [W]``
      - The hot water delivered less all the mains water taken in for it:
        ``X_mix_w_out − X_feed_w``
      - What the room air gains: ``X_a_iu_out − X_a_iu_in``
    * - ``X_grid_fuel [W]``
      - ``X_tot [W]``, with the pump of a solar collector loop and a UV lamp.
        With a PV array and a battery, ``E_grid_import [W]``
      - ``X_tot [W]``
    * - ``X_natural_in [W]``
      - The sum of the light absorbed by the collector (``X_sol_stc [W]``) or
        the array (``X_sol [W]``) and what the ground or the source water
        gives net. 0 for ASHPB without them
      - GSHP: what the ground gives net. ASHP: 0
    * - ``Xst_tank [W]``, ``Xst_ess [W]``
      - Change of the exergy in the tank and in the battery, negative while
        they give it back
      - None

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
  dead state. The sum of ``Xst_tank [W]`` over a period is the difference of
  the tank's exergy at its two ends only if ``T0`` does not change.

:class:`~tmhp.GroundSourceHeatPumpEmpirical` keeps its last step as
attributes, among them ``X_serv_net``, ``X_grid_fuel`` and ``X_natural_in``.

Keys that appear only in some results
=====================================

These are not in every default result. Composed variants (solar thermal, PV
and storage, UV lamp) add their own columns, described on :doc:`/concepts/shared/subsystems`
and :doc:`/concepts/models/gshpb`.

Check ``row.keys()`` or ``df.columns`` for the model, method and options
you chose. Within a frame an unavailable value can be ``None`` or NaN,
for example an off step's COP. Use ``isna()`` to find missing values.
An option can add an entire column. For example, ASHP's sensible-load
mode adds ``request_solves [-]`` and variable-level ASHPB runs add
``tank_level [-]``. The exergy columns of ASHP and GSHP appear in
dynamic runs and in ASHP's ``analyze_steady(postprocess=True)``.

.. list-table::
    :class: key-index
    :header-rows: 1
    :widths: 30 24 46

    * - Key
      - Appears when
      - Meaning
    * - ``failure_detail``
      - ASHPB (s), GSHPB (s), WSHPB (s) and GSHP
      - Which check rejected the point. See :doc:`/results/failure-reasons`.
        A boiler returns ``None`` unless it fails with
        ``cycle_invalid``, ASHPB with ``hx_not_converged``, or GSHPB and WSHPB
        with ``source_fluid_freezing``. GSHP returns ``None`` unless it fails with
        ``source_fluid_freezing``.
    * - ``dV_mix_w_out_unmet [m3/s]``
      - ASHPB (d), GSHPB (d), WSHPB (d) when the tank level varies
        (``tank_always_full=False`` or ``prevent_simultaneous_flow=True``)
      - Scheduled hot-water flow the tank could not supply at its lowest
        level.
    * - ``T_tank_w_top [°C]``, ``T_tank_w_bottom [°C]``, ``T_tank_w_out [°C]``
      - GSHPB (d) with ``tank_model="stratified"`` or ``"hybrid"``
      - Top-node, bottom-node and draw-off temperatures of the multi-node
        tank.
    * - ``T_tank_w_geomean_start [°C]``, ``T_tank_w_geomean [°C]``
      - GSHPB (d) with ``tank_model="stratified"`` or ``"hybrid"``
      - Geometric mean of the absolute temperature of the tank's water by
        volume, at the start and the end of the step. With the arithmetic
        mean ``T_tank_w [°C]`` it gives the exergy of all the nodes.
    * - ``T_ref_cond_sat_l_peak [°C]``
      - GSHPB (d) with ``tank_model="stratified"`` or ``"hybrid"``
      - Highest condensing temperature (bubble point) of the step's run:
        the level the run ends on when it warms the water around the coil,
        the condensing limit on a step held at the envelope stop. No heated
        node ends the step above it. ``T_ref_cond_sat_l [°C]`` on the same
        row is the mean over the run, the temperature the row's power
        belongs to. ``NaN`` on a step without a run.
    * - ``ground_temperature_residual [K]``, ``candidate_ground_flow_ratio``,
        ``flow_optimizer_method``
      - GSHP, GSHPB with the hydraulic pump model or
        ``ground_flow_control="optimal_power"``
      - Diagnostics of the coupled ground-flow solve (:doc:`/concepts/shared/ground-flow`).
        On every GSHP row of that solver (NaN or ``None`` where one does not
        apply).

Renamed keys
============

Each quantity has one key in every family, and the compressor reports the
three quantities of its maps. The table lists the keys that older code may
still read, with the key that replaces each. The results carry only the new
names: there is no alias, no old key next to the new one and no deprecation
warning, so code that reads an old name gets a ``KeyError`` (a ``dict``) or a
missing column (a frame). Validation results (``validation/results/``) and
the step goldens use the new column names. When each key changed is in the
`changelog <https://github.com/bet-lab/TMHP/blob/main/CHANGELOG.md>`__.

.. list-table::
    :class: former-index
    :header-rows: 1
    :widths: 32 28 40

    * - Old key (families)
      - New key
      - Note
    * - ``eta_is [-]``, ``eta_em [-]`` (GSHP, GSHPB)
      - none
      - Removed: no isentropic or electromechanical efficiency is defined. The compressor reports ``eta_ov [-]``, ``f_loss [-]`` and ``Q_cmp_loss [W]``.
    * - ``eta_cmp_isen [-]``, ``eta_cmp [-]`` (all)
      - none
      - Removed: no isentropic or electromechanical efficiency is defined. The compressor reports ``eta_ov [-]``, ``f_loss [-]`` and ``Q_cmp_loss [W]``.
    * - ``eta_cmp_vol [-]`` (all)
      - ``eta_v [-]``
      - The volumetric efficiency of the compressor maps.
    * - ``pressure_ratio`` (GSHP)
      - ``pr_cmp [-]``
      - The *value* ``"pressure_ratio"`` of ``capacity_binding`` is unchanged.
    * - ``pr_clamped`` (ASHPB)
      - ``pr_floor_active``
      - GSHP's name for the same condition.
    * - ``Q_ref_tank_request [W]`` (ASHPB)
      - ``Q_request [W]``
      - The duty requested, including on failed rows.
    * - ``Q_tank_load [W]`` (GSHPB, WSHPB)
      - ``Q_request [W]``
      - Already on every row. The dynamic ``Q_tank_load [W]`` was a step mean:
        ``Q_request [W]`` times ``runtime_fraction [-]``. A steady row that
        failed reported 0 there; ``Q_request [W]`` is the duty asked for.
    * - ``ground_flow_ref_ratio`` (GSHP, GSHPB)
      - ``ground_flow_ratio``
      - Always the same value.
    * - ``fan_flow_min_limit``, ``fan_flow_max_limit`` (ASHPB)
      - ``ou_fan_flow_min_limit``, ``ou_fan_flow_max_limit``
      - As ASHP. :func:`tmhp.hx_fan.calc_fan_operating_point` keeps its own
        ``fan_flow_min_limit`` / ``fan_flow_max_limit``.
    * - ``cmp_rps [rev/s]`` (GSHP, GSHPB)
      - removed
      - ``cmp_rpm [rpm] / 60``.
    * - ``T_cond [°C]`` (GSHPB, WSHPB)
      - ``T_ref_cond_sat_l [°C]``
      - Always the same value.
    * - ``err_Q_evap [W]`` (GSHP)
      - ``source_hx_residual [W]``
      - Source heat-exchanger residual.
    * - ``err_Q_ground [W]`` (GSHPB)
      - ``source_hx_residual [W]``
      - The pair of ``tank_hx_residual [W]``.
    * - ``err_Q_water [W]`` (WSHPB)
      - ``source_hx_residual [W]``
      - The pair of ``tank_hx_residual [W]``.
    * - ``X_bhe_in [W]``, ``X_bhe_out [W]`` (GSHPB, WSHPB)
      - ``X_bhe_f_in [W]``, ``X_bhe_f_out [W]``
      - GSHP's name: the flow exergy of the loop fluid at ``T_bhe_f_in`` /
        ``T_bhe_f_out``, the same definition in the three families.
    * - ``Xc_ref_ou [W]``, ``X_eff_ref_ou [-]`` (ASHPB)
      - ``Xc_ou_hx [W]``, ``X_eff_ou_hx [-]``
      - ASHP's name: the same control volume (refrigerant and outdoor air
        through the outdoor coil) and the same formula.
    * - ``X_eff_ref [-]`` (ASHPB, GSHPB, WSHPB)
      - ``X_ratio_ref_to_tank [-]``
      - The same value. It is a ratio, not an efficiency.
    * - ``X_eff_sys [-]`` (all), ``ex_eff_sys [-]`` (PV and battery variants)
      - none
      - Removed: the exergy efficiency of a system is that of a period
        (`Exergy efficiency of a period`_).

    * - ``capacity_ratio [-]``, ``part_load_factor [-]``, ``E_cycling_loss [W]``
        (ASHP, GSHP, ASHPB (s), GSHPB (s), WSHPB (s))
      - removed
      - No on/off cycling mean is computed at the speed floor: a request
        without an operating point is the off row (``failure_reason
        == "compressor_min_speed"`` below the minimum speed), so there is no
        capacity ratio, part-load factor or cycling loss to report.
    * - ``X_cycling_loss [W]`` (ASHP, GSHP (d))
      - removed
      - No cycling loss is computed, electrical or exergetic.
    * - ``runtime_fraction [-]`` (ASHP, GSHP, ASHPB (s), GSHPB (s), WSHPB (s))
      - removed
      - A steady row runs continuously or is off. A boiler's dynamic step keeps
        it: the share of the step the tank thermostat kept the compressor on.

Checking a result in code
=========================

.. code-block:: python

   ok = (df["failure_reason"] == "none") & df["converged"]
   running = df["hp_is_on"]
   below_range = df["failure_reason"] == "compressor_min_speed"   # off: the speed floor delivers more
   electricity_kWh = (df["E_tot [W]"] * dt_s).sum() / 3.6e6

These columns are in every frame of every family. Check ``hp_is_on``
alongside ``capacity_clamped``. A running unit delivering a reduced duty
reports ``"max"``. When the compressor at its minimum speed would deliver
more than requested, the unit stays off and reports ``"min"`` with
``failure_reason == "compressor_min_speed"``. Other failures can also
leave demand unmet. See :doc:`/results/failure-reasons` for the reasons.
