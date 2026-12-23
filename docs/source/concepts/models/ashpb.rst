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

Three quantities set that distance. Give a flow or a conductance to describe another plate.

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
       whose ``UA_tank_hx`` you give.
   * - ``UA_tank_hx``
     - 3,749 W/K for the 15 kW default
     - Conductance of the plate at the rated circulation flow. The default
       leaves 2.01 K between the condensing refrigerant and the leaving
       water, as the plate condensers of air-to-water units do
       (:doc:`/validation/defaults`).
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
   delivering 8 kW to a 45 °C tank at 2 °C and 84 % outdoor air condenses 9,516 W, 4.45 K above the
   tank water over 2,140 W/K (8 kW alone would give 3.74 K); with ``m_dot_w=0.2`` kg/s it condenses
   9,471 W over 828 W/K, 11.44 K above.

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

The upper set point has to lie below the *cut-out*, the tank temperature at which the nameplate duty
condenses at the refrigerant's limit ``T_cond_max`` (:doc:`/results/operating-limits`). The plate puts
it 7.0 K below that limit: at 68.0 °C for the default R290 unit, which keeps its 60–65 °C, and at
58.0 °C with R32, where the constructor lowers the set points to 53–58 °C and warns. At the cut-out
the compressor stops even if ``min_on_time_s`` has not passed. The row is an ordinary one with
``hp_stop_reason == "condensing_limit"``. A solar collector may heat the tank past the cut-out, up to
its own storage limit.

``analyze_steady`` has no thermostat: against a tank warmer than the cut-out it returns the duty the
limit leaves (``capacity_binding == "condensing_temperature"``), or the off state with
``failure_reason == "condensing_temp_above_max"``.

.. _ashpb-reduced-duty-charging:

Charging past the cut-out at reduced duty
-----------------------------------------

An inverter unit does not stop at the cut-out: it slows its compressor and goes on. With
``condensing_limit_control="reduce_duty"`` a dynamic run does the same. The duty falls as the tank
warms, and the charge ends at the set point or where the limit leaves less than the smallest duty the
compressor can hold. With R32 at 15 °C outdoor that is at 62.8 °C, instead of 58.0 °C with the
default, ``"stop"``.

In outdoor air below about −13 °C, and for a few degrees just above freezing, another limit or the
frost correction holds the compressor first. The reduced duty is then *withheld*: the charge ends at
the cut-out, and ``reduced_duty_withheld`` names the reason.
:ref:`Charging at the condensing limit <reduced-duty-charging>` shows the charge, the temperatures at
which it is withheld, and what to weigh before choosing the option.

Steady state below the minimum capacity
=======================================

The compressor cannot deliver less than its lowest speed gives, and that smallest duty grows with the
outdoor temperature. A steady request below it is off: no heat, no power, a COP of NaN. A dynamic run
does not meet this case, because the thermostat stores what the compressor delivers in the tank and
switches it.

.. chart:: operating-map
   :data: operating-map-ashpb
   :name: operating-map-ashpb-chart
   :alt: The duties the default ASHPB runs at over the outdoor temperature, with a switch for the tank temperature. Against a 50 °C tank the smallest duty rises from 1.9 kW at −15 °C to 8.1 kW at 35 °C, and the largest from 15.7 kW to over 40 kW. Requests below the smallest duty are off.

   Steady results of the default ASHPB, over the outdoor temperature. The line is the largest duty,
   with the limit that holds it; select its name for the way past it. Below the coloured area the
   unit is off. The step at 5 °C is the frost correction, which applies from there down.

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
   °C tank: the least floor delivery is 3.94 kW, and 4.0 kW runs at a COP of 3.41 with the outdoor
   fan at 0.27 m³/s, against 3.68 at 4.4 kW with the fan at 0.78 m³/s.

.. dropdown:: Hot water in very cold air: a small duty can fail on the discharge temperature

   At a large lift the compressor efficiency falls towards low speed, and the compressor envelope
   (:doc:`/results/operating-limits`) can refuse the point before ``rps_min`` is reached, for the
   discharge temperature, which the falling efficiency drives above ``T_dis_max`` even with the
   discharge-temperature control used up. The default 15 kW unit with R32 against a 55 °C tank at
   −24 °C outdoors runs down to about 1.7 kW (15.7 rev/s, suction quality 0.90 at the 150 °C limit)
   and no further; the pressure-ratio ceiling caps it at about 2.9 kW. A request refused from below
   has no operating point and is off with ``failure_reason == "discharge_temp_above_max"``; no
   larger duty is run in its place.

   Where the limits that refuse the duty from above (the pressure ratio, the outdoor coil, the
   condensing temperature, the discharge temperature itself at a larger lift) meet the one from
   below, no duty runs, and each request is off with the reason of the limit that refused it. The
   same unit at −24.8 °C: requests of 0.5 and 1 kW are off with ``"discharge_temp_above_max"``, and
   requests from 1.5 kW with ``"pr_above_max"``; at −25 °C every request from 0.5 to 6 kW is off
   with ``"pr_above_max"``.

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
   nameplate 15 kW in −15 °C air (115 rev/s). There the maps are followed as
   they are, and a steady row says ``efficiency_extrapolated``. Without calibration the defaults come
   close to the air-to-water catalogues of :doc:`/validation/index` on average (COP bias +1.2 %: low
   where the coil frosts, high in warm, humid air).

.. dropdown:: The rating points with 55 °C water, with R32

   With R32 the default 15 kW unit runs at pressure ratios 7.40 and 9.68 in the A−7/W55 and
   A−15/W55 rows of ``operating_range()`` (the EN 14511 water boundary: water entering at 47 °C and
   leaving at 55 °C at the nameplate duty), and without the control (``T_dis_max=None``) it
   discharges at 160 and 191 °C there. The discharge-temperature control holds ``T_dis_max`` (150
   °C) by lowering the suction superheat and then letting the suction go wet down to
   ``x_suction_min`` (by default 0.9 for every refrigerant): at those two rows with a suction
   quality of 0.994 and 0.936.

   A request it cannot hold runs at the largest smaller duty that it can (``capacity_clamped ==
   "max"``), or is refused when there is none (see :doc:`/concepts/shared/discharge-limit`).

Source-side mechanics
=====================

The outdoor coil is the ASHP's: an ε-NTU heat exchanger with a variable-speed fan, whose airflow the
model chooses at each step for the least electricity (:ref:`ashp-fan-control`). It sees the mass of the
air, and a cubic metre of cold air is heavier than one of warm air (:ref:`ashp-air-density`).

.. dropdown:: Fan power and coil conductance

   Fan electrical power follows the single-zone VAV part-load curve of PNNL-26917 (PRM Reference
   Manual, Table 50): a cubic in the ratio of the airflow to the rated airflow, with an electrical
   floor of 10 % of the rated fan power. The coil's ``UA`` follows the airflow (``UA_ou_rated ·
   (dV_ou_a / dV_fan_a_ref) ** n_ou``, ``n_ou`` 0.65), and its ε follows from that ``UA`` and the
   heat capacity rate of the airflow the operating-point search chooses. The rated fan power
   ``E_fan_rated`` is the rated flow times ``dP_fan_rated`` over ``eta_fan_rated`` (60 Pa and 0.6),
   or a catalogue fan power given as ``E_fan_rated`` itself (the two ways together are refused). At
   the rated flow the default curve draws 0.998 of it.

.. dropdown:: What the air density changes

   The coil exchanges heat with the mass of air the fan moves: ``dV_ou_a`` is a volume at the
   outdoor temperature ``T0``, and the air mass flow is ``air_density(T0) * dV_ou_a`` with the
   density of dry air at one standard atmosphere (:func:`tmhp.air_properties.air_density`; 1.42
   kg/m³ at −25 °C, 1.26 at 7 °C, 1.15 at 35 °C). ``NTU_ou [-]``, the outlet temperature
   ``T_ou_a_out`` (fan heat included) and the air exergy flows use that one mass flow. In a row
   without frost, ``c_a * rho(T0) * dV_ou_a * (T_ou_a_out - T0) = E_ou_fan - Q_ou_sensible``: the
   latent heat of a wet coil comes from the condensing water vapour and does not cool the air.

   Against standard air at 15 °C (1.225 kg/m³), the COP at nameplate capacity with the tank at 30 to
   55 °C is 0.6 to 1.0 % higher at −7 °C outdoors. The difference is within 0.2 % at 7 °C and within
   0.5 % from 25 to 45 °C.

.. _ashpb-wet-outdoor-coil:

Wet outdoor coil
----------------

By default the coil is wet, as on the ASHP (:ref:`ashp-wet-outdoor-coil`): it takes water out of the air
as well as heat, and the latent heat lets it carry its duty at a warmer evaporating temperature and a
smaller airflow. Here that is worth 4 % of the electricity:

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   for wet in (True, False):
       model = AirSourceHeatPumpBoiler(outdoor_wet_coil=wet)
       row = model.analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.84)
       print(f"{'Wet' if wet else 'Dry'} coil: {row['Q_ou_latent [W]']:.0f} W latent, COP {row['cop_sys [-]']:.2f}")

.. code-block:: text

   Wet coil: 1033 W latent, COP 2.88
   Dry coil: 0 W latent, COP 2.76

The humidity is that of the frost correction: ``RH_out`` of the call or ``RH_out_schedule`` of the run,
else 84 %. A real fin surface is warmer than the evaporating refrigerant and takes out less water, so
the latent heat here is an upper bound. ``Xc_ou_hx [W]`` of a wet row overstates the coil's exergy
destruction, because the air side carries only the temperature change.

.. dropdown:: The wet and the dry coil side by side

   The default 15 kW unit, 6 kW to a 45 °C tank at 2 °C and 84 %, with frost and defrost (each coil
   frosts at its own evaporating temperature, so the multipliers differ: capacity 0.843 dry and
   0.852 wet, power 0.919 and 0.928):

   .. list-table::
      :class: stack-narrow stack-term
      :header-rows: 1
      :widths: 40 30 30

      * - Outdoor coil
        - dry coil
        - wet coil (default)
      * - ``T_ref_evap_sat [°C]``
        - −2.32
        - −1.74
      * - ``dV_ou_a [m3/s]``
        - 1.174
        - 1.020
      * - ``E_ou_fan [W]``
        - 109.9
        - 71.4
      * - ``E_tot [W]``
        - 2,173
        - 2,083
      * - ``cop_sys [-]``
        - 2.761
        - 2.881
      * - ``Q_ou_sensible`` / ``Q_ou_latent [W]``
        - 4,456 / 0
        - 3,443 / 1,033
      * - ``w_ou_a_in`` → ``w_ou_a_out [g/kg]``
        - 3.68 → 3.68
        - 3.68 → 3.40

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
