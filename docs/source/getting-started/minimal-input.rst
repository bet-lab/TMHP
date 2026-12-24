=================
Size your machine
=================

TMHP is meant to run from a nameplate, not from a component datasheet. For
every model family three statements describe a machine:

1. **which family** — the class says what the heat comes from and where it
   goes (and, for a ground loop, that it is filled with antifreeze);
2. **the capacity** — ``hp_capacity`` [W], the nameplate duty at the family's
   rating point;
3. **the refrigerant** — ``ref``, a CoolProp fluid name.

Everything else has a default, and the defaults that describe the *size* of
the machine follow the capacity, so a 3 kW and a 30 kW unit of one family are
the same machine at two scales. This page says what each family needs from
you, what it fills in, and where each rule comes from.

What you give
=============

.. list-table::
    :header-rows: 1
    :widths: 14 20 22 44

    * - Family
      - Class (defaults)
      - ``hp_capacity`` is the duty at
      - An operating point needs
    * - ASHP — air to air, heating and cooling
      - :class:`~tmhp.AirSourceHeatPump` (4 kW, R32)
      - ISO 5151 T1 cooling: outdoor 35 °C, indoor 27 °C
      - ``Q_r_iu`` (load: negative heating, positive cooling), ``T0``
        (outdoor air), ``T_a_room``
    * - GSHP — ground to air, heating and cooling
      - :class:`~tmhp.GroundSourceHeatPump` (4 kW, R32)
      - ISO 13256-1 ground-loop cooling: liquid entering 25 °C, indoor 27 °C
      - ``Q_r_iu``, ``T0``, ``T_a_room``; the ground is ``Ts`` (16 °C) unless
        ``T_bhe_wall`` is given
    * - ASHPB — air to hot-water tank
      - :class:`~tmhp.AirSourceHeatPumpBoiler` (15 kW, R290)
      - EN 14511 A7/W55
      - ``T_tank_w``, ``T0`` (outdoor air), ``Q_ref_tank`` (heat to the tank)
    * - GSHPB — ground to hot-water tank
      - :class:`~tmhp.GroundSourceHeatPumpBoiler` (8 kW, R290)
      - EN 14511 B0/W55
      - ``T_tank_w``, ``T_source`` (loop fluid entering the heat pump),
        ``Q_ref_tank``
    * - WSHPB — water loop to hot-water tank
      - :class:`~tmhp.WaterSourceHeatPumpBoiler` (8 kW, R290)
      - EN 14511 W10/W55
      - ``T_tank_w``, ``T_source`` (source water entering), ``Q_ref_tank``

The constructor solves for the compressor speed that delivers
``hp_capacity`` at the :doc:`reference point </concepts/shared/compressor>`.
For all three boilers W55 means 55 °C leaving water. At the default
plate flow, water enters at 50 °C and gains 5 K at full duty.

.. code-block:: python

   from tmhp import (
       AirSourceHeatPump,
       AirSourceHeatPumpBoiler,
       GroundSourceHeatPump,
       GroundSourceHeatPumpBoiler,
       WaterSourceHeatPumpBoiler,
   )

   # Space conditioning: the load is signed (negative = heating).
   ashp = AirSourceHeatPump(hp_capacity=5_000, ref="R32")
   a2a = ashp.analyze_steady(Q_r_iu=-5_000, T0=7.0, T_a_room=20.0)

   gshp = GroundSourceHeatPump(hp_capacity=5_000, ref="R32")
   g2a = gshp.analyze_steady(Q_r_iu=-5_000, T0=0.0, T_a_room=20.0)

   # Water heating: the load is the heat the tank receives.
   ashpb = AirSourceHeatPumpBoiler(hp_capacity=9_000, ref="R290")
   a2w = ashpb.analyze_steady(T_tank_w=50.0, T0=7.0, Q_ref_tank=9_000)

   gshpb = GroundSourceHeatPumpBoiler(hp_capacity=9_000, ref="R290")
   g2w = gshpb.analyze_steady(T_tank_w=50.0, T_source=10.0, Q_ref_tank=9_000)

   wshpb = WaterSourceHeatPumpBoiler(hp_capacity=9_000, ref="R290")
   w2w = wshpb.analyze_steady(T_tank_w=50.0, T_source=10.0, Q_ref_tank=9_000)

   for name, row in [("ASHP", a2a), ("GSHP", g2a), ("ASHPB", a2w), ("GSHPB", g2w), ("WSHPB", w2w)]:
       print(f"{name:6s} {row['failure_reason']:5s} COP {row['cop_sys [-]']:.2f}")

Each call returns a running point (``failure_reason == "none"``) with a system
COP of 4.52, 5.48, 3.16, 3.14 and 3.19 respectively. The keys of the result
are listed in :doc:`/results/result-keys`. A time series needs the same
quantities as schedules; see :doc:`first-dynamic-simulation`.

What follows the capacity
=========================

Leave these out and they scale with ``hp_capacity``; pass a value and it is
used as given. The constructed model carries the result under the same name
(``ashp.LMTD_ou_cond_rated``, ``gshp.ground_flow_ref_lpm``, …), so a default can
always be read back.

.. list-table::
    :header-rows: 1
    :widths: 22 34 16 28

    * - Quantity
      - Default rule
      - Families
      - Where it comes from
    * - Compressor displacement ``V_cmp_ref``
      - ``hp_capacity / (ρ₁ · Δh · 53.2 rev/s)`` at the compressor catalogues'
        rating point: 3.01 cm³/rev per kW for R32, 5.62 for R290, 7.31 for
        R134a, in every family
      - all
      - :doc:`/validation/defaults`, *Compressor displacement*
    * - Compressor speed range
      - ``rps_rated`` solved at the rating point; ``rps_min`` 15 rev/s;
        ``rps_max`` = ``max(120, 1.5 × rps_rated)``
      - all
      - :doc:`/concepts/shared/compressor`,
        :doc:`/results/operating-limits`
    * - Outdoor-coil conductance
      - ``hp_capacity`` over the coil's rating-point LMTD, the mean
        temperature difference that carries the nameplate duty at the rated
        outdoor airflow: 5.0 K as a condenser (ASHP ``LMTD_ou_cond_rated``),
        6.5 K as an evaporator (ASHP ``LMTD_ou_evap_rated``, ASHPB
        ``LMTD_ou_rated``)
      - ASHP, ASHPB
      - :doc:`/validation/defaults`, *Heat-exchanger conductance*
    * - Indoor-coil conductance
      - ``hp_capacity`` over the rating-point LMTD ``LMTD_iu_rated`` at the
        rated indoor airflow: 6.5 K for ASHP, 7.5 K for GSHP
      - ASHP, GSHP
      - :doc:`/validation/defaults`; :ref:`GSHP capacity defaults <gshp-defaults>`
    * - Tank heat exchanger ``LMTD_tank_hx_rated``
      - A plate condenser with circulating water at
        ``m_dot_w_rated = hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated``
        5 K; its conductance is ``hp_capacity`` over a rating-point LMTD of
        4.0 K. ``m_dot_w_rated=0`` selects a coil without circulating water,
        whose ``LMTD_tank_hx_rated`` you give
      - ASHPB, GSHPB, WSHPB
      - :doc:`/validation/defaults`; :ref:`GSHPB default sizing <gshpb-defaults>`
    * - Source-side heat exchanger (liquid to refrigerant)
      - ``hp_capacity`` over the rating-point LMTD at the rated loop flow:
        6.5 K as an evaporator (GSHP ``LMTD_ground_evap_rated``, GSHPB
        ``LMTD_ground_rated``, WSHPB ``LMTD_water_rated``), 5.0 K as a
        condenser (GSHP ``LMTD_ground_cond_rated``)
      - GSHP, GSHPB, WSHPB
      - :ref:`GSHP <gshp-defaults>`, :ref:`GSHPB <gshpb-defaults>`, :ref:`WSHPB <wshpb-defaults>`
    * - Rated outdoor airflow
      - ASHP: the largest airflow single-split outdoor units of that capacity
        publish, ``0.1084 × kW + 0.1776`` m³/s (573 m³/h per kW at 3.5 kW,
        470 at 8 kW). ASHPB: the largest airflow air-to-water outdoor units
        publish, ``0.0864 × kW + 0.2208`` m³/s (heating-rated; 538 m³/h per
        kW at 3.5 kW, 410 at 8 kW, 364 at 15 kW). It is also the fan's
        largest airflow unless ``dV_ou_fan_a_max`` (ASHPB: ``dV_fan_a_max``)
        is given; the fan modulates down to 15 % of it
      - ASHP, ASHPB
      - :doc:`/validation/defaults`, *Maximum fan airflow*
    * - Rated indoor airflow
      - ASHP: the largest airflow wall-mounted indoor units publish,
        ``0.0320 × kW + 0.1035`` m³/s (222 m³/h per kW at 3.5 kW, 162 at
        8 kW); ``indoor_unit_type="floor_standing"`` selects that class.
        GSHP: of water-to-air units, ``0.0491 × kW + 0.1305`` m³/s.
        Modulating down to 15 %
      - ASHP, GSHP
      - :doc:`/validation/defaults`, *Maximum fan airflow*
    * - Fan power
      - From the airflow at 60 Pa and 60 % fan efficiency: at rated flow the
        ASHP outdoor fan draws 1.6 % of the nameplate at 3.5 kW and 1.2 % at
        15 kW, its indoor fan 0.6 % and 0.4 %; the ASHPB outdoor fan 1.5 %
      - ASHP, GSHP, ASHPB
      - :ref:`ASHP indoor airflow <ashp-indoor-airflow>`
    * - Source-loop flow
      - ``0.75 × hp_capacity / (ρ c · 3 K)``: a 3 K loop temperature
        difference at the rated source-side heat, with ``ρ c`` of the loop
        liquid — 3.84 L/min per kW of the default glycol (GSHP, GSHPB), 3.58
        of water (WSHPB)
      - GSHP, GSHPB, WSHPB
      - :ref:`GSHP capacity defaults <gshp-defaults>`
    * - Source-loop pump ``E_pmp``
      - 21.3 W per kW (75 W per ton, ASHRAE pumping grade B)
      - GSHP, GSHPB, WSHPB
      - :ref:`GSHP capacity defaults <gshp-defaults>`; :ref:`GSHPB default sizing <gshpb-defaults>`
    * - Borefield ``N_1``, ``N_2``, ``H_b``
      - Smallest near-square field that keeps the rated source-side heat
        (``0.75 × hp_capacity``) within 50 W per metre: 100 m boreholes for
        GSHP, 200 m for GSHPB
      - GSHP, GSHPB
      - :ref:`GSHP capacity defaults <gshp-defaults>`; :ref:`GSHPB default sizing <gshpb-defaults>`
    * - Source-water coil length ``H_b``
      - 200 m, or as long as 50 W per metre needs
      - WSHPB
      - :ref:`WSHPB default sizing <wshpb-defaults>`

The size that the rules give for a machine can be checked in one line:

.. code-block:: python

   from tmhp import GroundSourceHeatPump

   gshp = GroundSourceHeatPump(hp_capacity=30_000)

   print(gshp.N_1, gshp.N_2, gshp.H_b)   # 3 2 100.0  -> six 100 m boreholes
   print(gshp.ground_flow_ref_lpm)       # 115.3 L/min of 25 % ethylene glycol
   print(gshp.E_pmp)                     # 640 W
   print(gshp.UA_ground_rated)           # 6000 W/K (condensing; 4615 W/K evaporating)

The constructor warns (``UserWarning``) when a size you give contradicts the
rest — a borefield above 80 W/m, a loop flow that is laminar in the U-tubes, a
tank set point the refrigerant cannot reach — instead of solving it silently.

What follows the refrigerant
============================

.. list-table::
    :header-rows: 1
    :widths: 24 46 30

    * - Quantity
      - Default rule
      - Where it comes from
    * - Rated compressor speed
      - Solved for the fluid at the rating point, so the nameplate capacity
        is kept when the refrigerant is swapped. The displacement follows the
        refrigerant in every family, so the rated speed moves little with the
        fluid: over R32, R290, R410A, R134a, R600a, R1234yf and R1234ze(E)
        37–39 rev/s for the default GSHP, 47 ASHP, 49–53 WSHPB, 55–61
        ASHPB and 63–74 GSHPB (its rating point is B0/W55)
      - :doc:`/concepts/refrigerant-and-coolprop`
    * - Discharge-temperature limit ``T_dis_max``
      - 150 °C for R32, 135 °C for every other refrigerant
      - :doc:`/results/operating-limits`
    * - Condensing limit ``T_cond_max``
      - R410A, R32, R407C 65 °C; R290, R1234yf 75 °C; R134a 80 °C; R717
        70 °C; otherwise the dew point at 0.9 of the critical pressure
      - :doc:`/results/operating-limits`, *Condensing limit*
    * - Highest tank set point (boilers)
      - ``T_cond_max`` less the tank heat-exchanger approach at the smallest
        duty the compressor runs at: a ``T_tank_w_upper_bound`` above it is
        capped with a ``UserWarning`` (63 °C for R410A and R32, 73 °C for
        R290). At the nameplate duty the approach is 7.0 K; the multi-node
        tanks of GSHPB, and ``condensing_limit_control="stop"``, end there
        (58 and 68 °C)
      - :ref:`GSHPB default sizing <gshpb-defaults>`

The default refrigerants are chosen so the default machine runs inside these
limits: R32 for the space-conditioning families and R290 for the three
water-heating families (ASHPB with a 60–65 °C tank band, GSHPB and WSHPB with
55–65 °C).

What is on by default
=====================

These defaults describe how a real unit behaves at the edges of its range.
Each can be switched off to see the bare cycle.

.. list-table::
    :header-rows: 1
    :widths: 24 46 30

    * - Behaviour
      - Default
      - Switch
    * - Compressor envelope
      - A point outside it is not returned as running: pressure ratio above
        11, discharge above ``T_dis_max`` (the suction dry at the set
        superheat) or condensing above ``T_cond_max``. A request that a
        smaller duty meets runs at that duty
      - ``PR_cycle_max``, ``T_dis_max=None``, ``T_cond_max=None``
        (:doc:`/results/operating-limits`); ``x_suction_min`` below 1 cools
        the suction to hold ``T_dis_max`` (:ref:`suction-cooling-option`)
    * - Below the minimum speed
      - No on/off cycling and no minimum output set beforehand: a request no
        operating point delivers is the unit off, the whole request unmet
        (``failure_reason == "compressor_min_speed"`` where the speed floor
        delivers more)
      - ``rps_min`` (:ref:`ASHP <ashp-part-load>`, :ref:`GSHPB <boiler-steady-min-capacity>`)
    * - Frost and defrost
      - ASHP heating and ASHPB at and below 5 °C outdoor carry the
        EnergyPlus frost adjustment at 84 % relative humidity, evaluated at
        the evaporating temperature of the operating point
      - ``defrost=None``; ``RH_out`` per call, ``RH_out_schedule`` in a
        dynamic run; ``DefrostModel(coil_temperature="correlation")`` for
        EnergyPlus' estimated coil temperature (:ref:`ASHP <ashp-frost>`,
        :ref:`ASHPB <ashpb-frost>`)
    * - Dynamic borehole
      - GSHP and GSHPB resolve the heat capacity of fluid, pipe and grout
        and the fluid transit
      - ``borehole_dynamics=False`` (:doc:`/concepts/shared/ground-response`)
    * - Source-loop liquid and its freezing limit
      - GSHP and GSHPB run on 25 % ethylene glycol (``"MEG-25%"``), WSHPB on
        water. The loop liquid is never colder than its freezing point plus
        3 K (−8.0 °C for the glycol, 3 °C for water): a duty that would chill
        it further is reduced, and when none fits the unit is off with
        ``failure_reason == "source_fluid_freezing"``
      - ``source_fluid`` (``"water"``, ``"MPG-30%"``, …)
        (:ref:`source-fluid`)
    * - Tank thermostat (boilers, dynamic)
      - Heats between ``T_tank_w_lower_bound`` and ``T_tank_w_upper_bound``,
        switching inside a step; no minimum run or rest time
      - ``min_on_time_s``, ``min_off_time_s``, ``hp_on_schedule``
        (:ref:`time-step-and-thermostat`)

What does not follow the capacity
=================================

A few defaults describe an installation rather than a machine and stay where
they are when ``hp_capacity`` changes. Check them when your case is far from
the default size.

.. list-table::
    :header-rows: 1
    :widths: 30 40 30

    * - Quantity
      - Default
      - Families
    * - Tank volume (``r0``, ``H``)
      - 151 L (ASHPB), 101 L (GSHPB, WSHPB)
      - boilers
    * - Thermostat band
      - 60–65 °C (ASHPB), 55–65 °C (GSHPB, WSHPB)
      - boilers
    * - Hot-water set point and mains temperature
      - 40 °C at the tap, 15 °C mains
      - boilers
    * - Ground
      - 16 °C undisturbed, conductivity 2.0 W/(m K), 6 m borehole spacing,
        single U-tube in a 160 mm borehole
      - GSHP, GSHPB
    * - Superheat and subcooling
      - 5 K / 3 K (ASHP, GSHPB), 5 K / 5 K (GSHP, ASHPB, WSHPB). The superheat
        holds at every operating point (:ref:`fixed-superheat`), the subcooling
        where the condenser approach admits it
      - all
    * - Room temperature when none is given
      - 27 °C (the cooling rating condition) — pass ``T_a_room`` for heating
      - ASHP, GSHP

When you know more
==================

Any default can be replaced one at a time: a rating-point LMTD, a catalogue
airflow, scale factors on the compressor maps as
``compressor_scale``. The
validation harness does exactly that with what manufacturers publish
(:doc:`/validation/index`), and :doc:`/contributing/adding-a-catalogue` shows
the pattern. What the models leave out altogether is listed in
:doc:`/concepts/scope-and-limits`.
