.. rst-class:: model-theory

============
ASHPB theory
============

.. |ashpb| raw:: html

   <span class="glossary" data-term="ashpb">ASHPB</span>

For a working example and the main inputs, see the :doc:`ASHPB guide </models/ashpb>`.

Overview
========

|ashpb| (air-to-water), the class :class:`tmhp.AirSourceHeatPumpBoiler`, takes heat from the outdoor
air and gives it to a hot-water tank. In every step it closes one refrigerant cycle between two heat
exchangers: an outdoor coil with a variable-speed fan, and a plate through which a pump sends tank
water. This page gives what is particular to that machine: the plate, the thermostat, the smallest
duty and the outdoor coil.

.. figure:: ../../_static/system_schematic.png
    :name: ashpb-system-diagram
    :alt: ASHPB system with outdoor unit, refrigerant loop, hot-water tank, and mixing valve.
    :align: center
    :width: 100%

    The outdoor unit, the refrigerant loop, the hot-water tank and the mixing valve. The condenser is
    drawn as a coil in the tank; by default it is a plate outside it, through which a pump sends tank
    water. The results call the heat of the evaporator ``Q_ref_ou``, that of the condenser
    ``Q_ref_tank`` and the power of the fan ``E_ou_fan``. The other models put the same compressor and
    expansion valve between other heat exchangers.

Sink-side mechanics
===================

.. _ashpb-tank-hx:

Tank heat exchanger
-------------------

The refrigerant condenses at one temperature along the whole plate, and the tank water warms toward it.
The larger the duty, the further above the tank the cycle has to condense: at the default circulation
flow the plate carries 2,140 W for each kelvin between the two, so half the duty needs half the
distance.

.. chart:: xy-chart
   :data: tank-plate
   :name: tank-plate-chart
   :alt: Temperatures along the plate at 7.5 and 15 kW with a 50 °C tank. At 7.5 kW the refrigerant condenses at 53.5 °C, 3.5 K above the tank, and the water returns at 52.5 °C. At 15 kW it condenses at 57.0 °C, 7.0 K above the tank, and the water returns at 55.0 °C.

   The default 15 kW unit at half and at full duty against a tank at 50 °C, with an outdoor coil that
   does not frost.

Three quantities set that distance. Give a flow or a rating-point LMTD to describe another plate.

.. list-table::
   :class: stack-narrow stack-term
   :header-rows: 1
   :widths: 22 34 44

   * - Argument
     - Default
     - Rule
   * - ``m_dot_w_rated``
     - ``hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated`` 5 K
     - Circulation flow through the plate [kg/s], ``c_w`` 4,186 J/(kg·K):
       0.717 kg/s for the 15 kW default. ``analyze_steady(...,
       m_dot_w=...)`` solves one call at another flow. ``0`` selects a coil
       without circulating water, working against the tank temperature,
       whose ``LMTD_tank_hx_rated`` you give.
   * - ``LMTD_tank_hx_rated``
     - 4.0 K
     - Rating-point LMTD of the plate at the rated circulation flow, where
       it carries the nameplate (:doc:`/validation/defaults`). Its
       conductance is ``UA_tank_hx = hp_capacity / LMTD_tank_hx_rated``,
       3,750 W/K for the 15 kW default. A smaller LMTD is a larger plate.
   * - ``K_tank_hx`` (property)
     - ``C_w (1 − exp(−UA_tank_hx / C_w))``, ``C_w = m_dot_w_rated · c_w``
     - Heat the plate carries per kelvin of condensing temperature above
       the entering tank water [W/K]; ``UA_tank_hx`` itself without
       circulating water. 2,140 W/K for the 15 kW default, so its nameplate
       duty condenses 7.01 K above the tank water.

The pump that circulates this water is not modelled: ``E_tot [W]`` is ``E_cmp + E_ou_fan`` (plus
``E_uv`` with a UV lamp, see :doc:`/concepts/shared/subsystems`), and no pump heat reaches the
water.

.. dropdown:: The distance in a result row, and at another flow

   ``T_tank_w`` is the temperature of the water entering the plate; the refrigerant condenses above
   it by ``dT_ref_tank [K]``, the heat the cycle condenses over the plate's conductance at the
   call's circulation flow. That heat is the frost-free cycle's, ``Q_ref_tank_frost_free [W]``,
   which is ``Q_ref_tank`` where nothing frosts; the conductance is ``K_tank_hx`` at
   ``m_dot_w_rated`` and is recomputed for a call that gives ``m_dot_w``. The default unit
   delivering 8 kW to a 45 °C tank at 2 °C and 84 % outdoor air condenses 9,733 W, 4.55 K above the
   tank water over 2,140 W/K (8 kW alone would give 3.74 K); with ``m_dot_w=0.2`` kg/s it condenses
   9,733 W over 828 W/K, 11.76 K above.

Tank
----

ASHPB and its variants heat one fully mixed tank: a single temperature ``T_tank_w [°C]``, which the
thermostat reads, the plate draws and a tap receives. ASHPB has no ``tank_model`` argument.
:doc:`/concepts/shared/tank` gives the balance of a step, the hot water a run reports and the layered
tanks of :doc:`gshpb`.

Tank thermostat
===============

In a dynamic run the compressor cycles between ``T_tank_w_lower_bound`` and ``T_tank_w_upper_bound``
(60 and 65 °C by default). The thermostat is followed inside each step
(:ref:`time-step-and-thermostat`), so a row gives the share of the step the compressor ran
(``runtime_fraction [-]``), its starts (``hp_starts [-]``) and heat and power averaged over the step.
``min_on_time_s`` and ``min_off_time_s`` (0 by default) hold the compressor to a minimum run and rest
time. The :doc:`24-hour example </getting-started/first-dynamic-simulation>` runs one.

The refrigerant's condensing limit ``T_cond_max`` can end a charge before the upper set point
(:doc:`/results/operating-limits`). The tank temperature at which the nameplate duty condenses at that
limit is the *cut-out*. The plate puts it 7.0 K below the limit: at 68.0 °C for the default R290 unit,
which keeps its 60–65 °C, and at 58.0 °C with R32. Above the cut-out a dynamic run charges on at a
reduced duty (below). With R32 at 7 °C outdoor that takes the tank to 62.9 °C, so the constructor lowers
the set points to 60–62.9 °C and warns. At the end of the charge the compressor stops even if
``min_on_time_s`` has not passed. The row is an ordinary one with
``hp_stop_reason == "condensing_limit"``. A solar collector may heat the tank further, up to its own
storage limit.

``analyze_steady`` has no thermostat: against a tank warmer than the cut-out it returns the duty the
limit leaves (``capacity_binding == "condensing_temperature"``), or the off state with
``failure_reason == "condensing_temp_above_max"``.

.. _ashpb-reduced-duty-charging:

Charging past the cut-out at reduced duty
-----------------------------------------

At the cut-out an inverter unit slows its compressor and goes on, and a dynamic run does the same. The
duty falls as the tank warms, and the charge ends at the set point or where the limit leaves less than
the smallest duty the compressor can hold. With R32 at 15 °C outdoor that is at 62.8 °C.
``condensing_limit_control="stop"`` ends the charge at the cut-out, 58.0 °C, as a fixed-speed unit does.

Where another limit acts first, the reduced duty is *withheld*: the charge goes no further than the
cut-out, and where it gets there ``reduced_duty_withheld`` names the reason. At the default outdoor
humidity this is so with the default R290 in outdoor air from −13 °C down, and with R32 from −3 °C down.
:ref:`Charging at the condensing limit <reduced-duty-charging>` shows the charge, the temperatures at
which it is withheld, and what to keep in mind with either option.

Steady state below the minimum capacity
=======================================

The compressor cannot deliver less than its lowest speed gives, and that smallest duty grows with the
outdoor temperature (:ref:`operating map <ashpb-operating-map>`). A steady request below it is off: no
heat, no power, a COP of NaN. A dynamic run does not meet this case, because the thermostat stores what
the compressor delivers in the tank and switches it.

The row of such a request says so:

- ``failure_reason == "compressor_min_speed"``, with ``capacity_clamped == "min"`` and
  ``capacity_binding == "compressor"``.
- ``Q_request [W]`` is the request and ``Q_ref_tank [W]`` is zero: all of it is unmet.
- ``Q_min [W]`` is the smallest duty found at that point, and NaN on every other row.

.. note::

   A catalogue's part-load COP (EN 14825) belongs to the *declared capacity*: the unit running at its
   lowest step when the load is below it. The standard applies a cycling degradation afterwards, in
   the bin calculation; the model applies none. Compare a certified part-load COP with the row of its
   declared capacity.

.. dropdown:: How the smallest duty is searched, and why the COP falls just above it

   There is no minimum output set beforehand (:mod:`tmhp.min_capacity`). Each request is searched
   for an operating point that delivers it, at or above ``rps_min``, with the outdoor fan inside
   its airflow range and the cycle inside the compressor envelope.

   On the speed floor the outdoor fan still has a range to choose from, and each airflow is a
   machine that delivers a different heat. None of them is an operating point of a smaller request,
   so the search ranks them after every operating point and, among themselves, by the heat they
   deliver: it moves towards the approach at which the floor delivers least, next to which lie the
   operating points of a small request (the coil turned down to its smallest airflow).

   Among the operating points of a request the ranking is the least ``E_tot``, at any tank
   temperature: a request that the most efficient floor approach delivers runs there. Just above
   the least floor delivery the only operating points are such turned-down coils, and the COP
   falls. The default 15 kW unit (R290) at 7 °C outdoor air and 84 % relative humidity against a 45
   °C tank: the least floor delivery is 4.16 kW, and 4.2 kW runs at a COP of 2.78 with the outdoor
   fan at 0.26 m³/s, against 2.88 at 4.4 kW with the fan at 0.37 m³/s.

.. dropdown:: Hot water in cold air with R32: the discharge temperature ends the range

   At a large lift the discharge temperature ends the range that runs. The suction stays dry at the
   set superheat by default, so the discharge limit (:doc:`/concepts/shared/discharge-limit`) holds
   the cycle below the nameplate duty before the pressure-ratio ceiling does. The default 15 kW unit
   with R32 against a 55 °C tank at −7 °C outdoors runs from about 4.9 kW to about 11.4 kW. The
   discharge reaches its 150 °C limit at both ends, because it is coolest at a middle speed. A larger
   request runs at the upper end (``capacity_binding == "discharge_temperature"``), and a smaller one is
   off. At −9 °C no duty runs: every request from 0.5 to 15 kW is off with
   ``failure_reason == "discharge_temp_above_max"``.

   Where the limits that refuse the duty from above (the pressure ratio, the outdoor coil, the
   condensing temperature, the discharge temperature) meet one from below (the speed floor, or the
   discharge temperature at low speed, where the efficiency falls), no duty runs, and each request is
   off. No larger duty is run in place of a request refused from below. The reason is that of the
   limit that refused the request, or the discharge or the condensing temperature where it refuses
   the smallest duty tried. ``x_suction_min`` below 1 describes a unit that cools its suction to hold
   the discharge temperature (:ref:`suction-cooling-option`).

Default compressor efficiencies
===============================

Without a compressor of your own, ``AirSourceHeatPumpBoiler`` takes its volumetric efficiency, overall
efficiency and heat loss from the default compressor maps. They come from one measured R290 scroll and serve every family and
refrigerant. ``E_cmp [W]`` is the input to the inverter; there is no separate drive model.
:doc:`/concepts/shared/compressor` shows what they do to the cycle, and
:doc:`/validation/compressor-maps` gives their data and how far these reach. ``compressor_scale``
moves the maps to another compressor (:doc:`/tutorials/calibrate-compressor` fits it to a catalogue).

.. warning::

   The default compressor is measured between 30 and 110 rev/s and in a limited range of pressure ratio
   and evaporating temperature; the machine runs from 15 to 120 rev/s and up to a pressure ratio of 11.
   Heating a tank at 55 °C, the default unit is outside it at 8 kW in 7 °C air (29 rev/s) and at its
   nameplate 15 kW in −15 °C air (113 rev/s). There the maps are followed as
   they are, and a steady row says ``efficiency_extrapolated``. Without calibration the defaults come
   close to the air-to-water catalogues of :doc:`/validation/index` on average (COP bias +1.7 %: low
   where the coil frosts, high in warm, humid air).

.. dropdown:: The rating points with 55 °C water, with R32

   With R32 the default 15 kW unit does not deliver its nameplate duty in the A−10/W55 and A−15/W55
   rows of ``operating_range()`` (the EN 14511 water boundary: water entering at 47 °C and leaving at
   55 °C at the nameplate duty): the discharge limit ``T_dis_max`` (150 °C) holds it at 13.3 kW in the
   first, at a pressure ratio of 7.87, and at 6.8 kW in the second, at 8.25. Without the limit
   (``T_dis_max=None``) it delivers the 15 kW and discharges at 156 and 173 °C there.

   The suction stays dry at the set superheat (with
   ``x_suction_min`` below 1 it is cooled at the limit instead). A request the limit refuses runs at
   a smaller duty the search finds (``capacity_clamped == "max"``), or is off when there is none
   (see :doc:`/concepts/shared/discharge-limit`).

Source-side mechanics
=====================

The outdoor coil is the ASHP's: an ε-NTU heat exchanger with a variable-speed fan, whose airflow the
model chooses at each step for the least electricity (:ref:`ashp-fan-control`). It sees the mass of the
air, and a cubic metre of cold air is heavier than one of warm air (:ref:`ashp-air-density`).

.. dropdown:: Fan power and coil conductance

   Fan electrical power follows the single-zone VAV part-load curve of PNNL-26917 (PRM Reference
   Manual, Table 50): a cubic in the ratio of the airflow to the rated airflow, with an electrical
   floor of 10 % of the rated fan power. The rated fan power ``E_fan_rated`` is the rated flow times
   ``dP_fan_rated`` over ``eta_fan_rated`` (60 Pa and 0.6), or a catalogue fan power given as
   ``E_fan_rated`` itself (the two ways together are refused). At the rated flow the default curve
   draws 0.998 of it.

   The conductance of the coil at its rated airflow is ``UA_ou_rated = hp_capacity / LMTD_ou_rated``,
   from the rating-point LMTD of the coil (``LMTD_ou_rated``, 6.5 K by default). It follows the
   airflow as ``(dV_ou_a / dV_fan_a_ref) ** n_ou`` with ``n_ou`` 0.65, and the ε of the coil follows
   from it and the heat capacity rate of the airflow the operating-point search chooses.

.. dropdown:: What the air density changes

   The coil exchanges heat with the mass of air the fan moves: ``dV_ou_a`` is a volume at the
   outdoor temperature ``T0``, and the air mass flow is ``air_density(T0) * dV_ou_a`` with the
   density of dry air at one standard atmosphere (:func:`tmhp.air_properties.air_density`; 1.42
   kg/m³ at −25 °C, 1.26 at 7 °C, 1.15 at 35 °C). ``NTU_ou [-]``, the outlet temperature
   ``T_ou_a_out`` (fan heat included) and the air exergy flows use that one mass flow. In a row
   without frost, ``c_a * rho(T0) * dV_ou_a * (T_ou_a_out - T0) = E_ou_fan - Q_ou_sensible``: the
   latent heat of a wet coil comes from the condensing water vapour and does not cool the air.

   Against standard air at 15 °C (1.225 kg/m³), the COP at nameplate capacity with the tank at 30 to
   55 °C is 0.7 to 1.1 % higher at −7 °C outdoors. The difference is within 0.2 % at 7 °C and within
   1.0 % from 25 to 45 °C.

.. _ashpb-wet-outdoor-coil:

Wet outdoor coil
----------------

By default the coil is wet, as on the ASHP (:ref:`ashp-wet-outdoor-coil`): it takes water out of the air
as well as heat, and the latent heat lets it carry its duty at a warmer evaporating temperature or a
smaller airflow. Here that is worth 1 % of the electricity:

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   for wet in (True, False):
       model = AirSourceHeatPumpBoiler(outdoor_wet_coil=wet)
       row = model.analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.84)
       print(f"{'Wet' if wet else 'Dry'} coil: {row['Q_ou_latent [W]']:.0f} W latent, COP {row['cop_sys [-]']:.2f}")

.. code-block:: text

   Wet coil: 1,245 W latent, COP 2.66
   Dry coil: 0 W latent, COP 2.63

The humidity is that of the frost correction: ``RH_out`` of the call or ``RH_out_schedule`` of the run,
else 84 %. A real fin surface is warmer than the evaporating refrigerant and takes out less water, so
the latent heat here is an upper bound. ``Xc_ou_hx [W]`` of a wet row overstates the coil's exergy
destruction, because the air side carries only the temperature change.

.. dropdown:: The wet and the dry coil side by side

   The default 15 kW unit, 6 kW to a 45 °C tank at 2 °C and 84 %, with frost and defrost. At this load both
   coils run at the smallest approach the superheat admits (:ref:`fixed-superheat`), so the latent heat saves
   outdoor air and does not raise the evaporating temperature. The multipliers of the two are the same, 0.826
   for the capacity and 0.901 for the power:

   .. list-table::
      :class: stack-narrow stack-term
      :header-rows: 1
      :widths: 40 30 30

      * - Outdoor coil
        - dry coil
        - wet coil (default)
      * - ``T_ref_evap_sat [°C]``
        - −3.50
        - −3.50
      * - ``dV_ou_a [m3/s]``
        - 0.777
        - 0.507
      * - ``E_ou_fan [W]``
        - 42.5
        - 14.7
      * - ``E_tot [W]``
        - 2,286
        - 2,258
      * - ``cop_sys [-]``
        - 2.625
        - 2.658
      * - ``Q_ou_sensible`` / ``Q_ou_latent [W]``
        - 4,098 / 0
        - 2,853 / 1,245
      * - ``w_ou_a_in`` → ``w_ou_a_out [g/kg]``
        - 3.68 → 3.68
        - 3.68 → 3.00

Frost and defrost
=================

``AirSourceHeatPumpBoiler`` charges the tank under the frost adjustment that both air-source
models share (:doc:`/concepts/shared/frost`). Each steady row, and the running cycle of each
dynamic step, is the mean over frosting and defrost of the outdoor coil, with the adjustment
evaluated by default at the evaporating temperature of the operating point. The frost layer
itself is not in the coil equation.

Composed variants
=================

Three classes add a component to this boiler. :doc:`/models/solar-and-battery` lists what each adds,
with its inputs and keys, and runs a day of the last; :doc:`/tutorials/solar-preheat` runs a day of the first.
The equations of the collector, the battery and the UV lamp are in :doc:`/concepts/shared/subsystems`.

- :class:`tmhp.ASHPB_STC_preheat`: a solar collector heats the mains water before it enters the tank.
- :class:`tmhp.ASHPB_STC_tank`: a pumped collector loop heats the tank, up to a storage limit
  (``T_stc_tank_max``, 85 °C).
- :class:`tmhp.ASHPB_PV_ESS`: a photovoltaic array and a battery supply the boiler before the grid does.

Validation
==========

ASHPB and ASHP are compared with the catalogues of 17 units, 15 of which are scored.
:doc:`/validation/index` has the parity plot, the result of each unit and the two shown but not
scored.
