=================
Size your machine
=================

You name the machine, its capacity and its refrigerant. TMHP chooses the rest:
the compressor, the heat exchangers, the fans, the pump and the boreholes all
follow the nameplate, so a 3 kW and a 30 kW unit are one design at two sizes.
Any of these values can be replaced by the one you know.

What you give
=============

- **The class** says where the heat comes from and where it goes.
- ``hp_capacity`` [W] is the nameplate duty at the rating point of the class.
- ``ref`` is the refrigerant, a CoolProp fluid name.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 40 30 30

    * - Machine and its defaults
      - ``hp_capacity`` is the duty at
      - An operating point needs
    * - **ASHP**, air to room air: :class:`~tmhp.AirSourceHeatPump` (4 kW, R32)
      - ISO 5151 T1 cooling: outdoor 35 °C, indoor 27 °C
      - ``Q_r_iu``, ``T0``, ``T_a_room``; in cooling ``RH_room``, 47 % unless given
    * - **GSHP**, ground to room air: :class:`~tmhp.GroundSourceHeatPump`
        (4 kW, R32)
      - ISO 13256-1 ground-loop cooling: liquid entering 25 °C, indoor 27 °C
      - ``Q_r_iu``, ``T0``, ``T_a_room``
    * - **ASHPB**, air to hot water: :class:`~tmhp.AirSourceHeatPumpBoiler`
        (15 kW, R290)
      - EN 14511 A7/W55
      - ``Q_ref_tank``, ``T0``, ``T_tank_w``
    * - **GSHPB**, ground to hot water:
        :class:`~tmhp.GroundSourceHeatPumpBoiler` (8 kW, R290)
      - EN 14511 B0/W55
      - ``Q_ref_tank``, ``T_source``, ``T_tank_w``
    * - **WSHPB**, water loop to hot water:
        :class:`~tmhp.WaterSourceHeatPumpBoiler` (8 kW, R290)
      - EN 14511 W10/W55
      - ``Q_ref_tank``, ``T_source``, ``T_tank_w``

The room load ``Q_r_iu`` is negative for heating and positive for cooling;
``Q_ref_tank`` is the heat the tank receives. ``T0`` is the outdoor air and
``T_source`` the liquid that enters the heat pump. The ground of a GSHP is at
``Ts`` (16 °C) unless you give ``T_bhe_wall``. W55 is
:ref:`55 °C leaving water <rating-water-temperature>`.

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

   for row in (a2a, g2a, a2w, g2w, w2w):
       print(row["failure_reason"], round(row["cop_sys [-]"], 2))

Each call returns a running point (``failure_reason == "none"``) with a system
COP of 4.90, 5.84, 3.16, 3.13 and 3.18 respectively. The keys of the result
are listed in :doc:`/results/result-keys`. A time series needs the same
quantities as schedules; see :doc:`first-dynamic-simulation`.

What follows the capacity
=========================

.. chart:: xy-chart
   :data: capacity-defaults
   :name: capacity-defaults
   :alt: Default sizes of the ASHPB over its nominal capacity from 3 to 30 kW. Displacement, coil conductance and airflow rise with the capacity. At 9 kW they are 51 cm³, 1,385 W/K and 1.00 m³/s. The tank stays at 151 L.

   An ASHPB with R290, built at each capacity. The marked one is the ``ashpb`` of
   the code above. The machine grows with ``hp_capacity``; the tank does not.

The five machines of the code above get these sizes: 5 kW for the ASHP and the
GSHP, 9 kW for the boilers. The size of a heat exchanger is its rating-point
LMTD, the mean temperature difference at which it carries ``hp_capacity``. The
conductance is ``hp_capacity`` over this LMTD, so a smaller LMTD is a larger
exchanger.

.. tab-set::

   .. tab-item:: ASHP

      .. list-table::
         :header-rows: 1
         :widths: 47 17 36

         * - Size and its argument
           - Value
           - Rule
         * - Displacement ``V_cmp_ref``
           - 15.1 cm³
           - 3.01 cm³ per kW with R32
         * - Rated speed ``rps_rated``
           - 49.3 rev/s
           - Delivers ``hp_capacity`` at the rating point
         * - Outdoor coil ``LMTD_ou_cond_rated``
           - 5.0 K
           - 1,000 W/K as a condenser
         * - Outdoor coil ``LMTD_ou_evap_rated``
           - 6.5 K
           - 769 W/K as an evaporator
         * - Outdoor airflow ``dV_ou_fan_a_rated``
           - 0.72 m³/s
           - 0.1084 × kW + 0.1776
         * - Outdoor fan ``E_ou_fan_rated``
           - 72 W
           - 60 Pa at 60 % fan efficiency
         * - Indoor coil ``LMTD_iu_rated``
           - 6.5 K
           - 769 W/K
         * - Indoor airflow ``dV_iu_fan_a_rated``
           - 0.26 m³/s
           - 0.0320 × kW + 0.1035
         * - Indoor fan ``E_iu_fan_rated``
           - 26 W
           - 60 Pa at 60 % fan efficiency

   .. tab-item:: GSHP

      .. list-table::
         :header-rows: 1
         :widths: 47 17 36

         * - Size and its argument
           - Value
           - Rule
         * - Displacement ``V_cmp_ref``
           - 15.1 cm³
           - 3.01 cm³ per kW with R32
         * - Rated speed ``rps_rated``
           - 39.7 rev/s
           - Delivers ``hp_capacity`` at the rating point
         * - Loop exchanger ``LMTD_ground_cond_rated``
           - 5.0 K
           - 1,000 W/K as a condenser
         * - Loop exchanger ``LMTD_ground_evap_rated``
           - 6.5 K
           - 769 W/K as an evaporator
         * - Loop flow ``ground_flow_ref_lpm``
           - 19.2 L/min
           - The liquid changes by 3 K
         * - Loop pump ``E_pmp``
           - 107 W
           - 21.3 W per kW
         * - Boreholes ``N_1``, ``N_2``, ``H_b``
           - 1 × 1 × 100 m
           - At most 50 W per metre
         * - Indoor coil ``LMTD_iu_rated``
           - 7.5 K
           - 667 W/K
         * - Indoor airflow ``dV_iu_fan_a_rated``
           - 0.38 m³/s
           - 0.0491 × kW + 0.1305
         * - Indoor fan ``E_iu_fan_rated``
           - 38 W
           - 60 Pa at 60 % fan efficiency

   .. tab-item:: ASHPB

      .. list-table::
         :header-rows: 1
         :widths: 47 17 36

         * - Size and its argument
           - Value
           - Rule
         * - Displacement ``V_cmp_ref``
           - 50.6 cm³
           - 5.62 cm³ per kW with R290
         * - Rated speed ``rps_rated``
           - 57.1 rev/s
           - Delivers ``hp_capacity`` at the rating point
         * - Outdoor coil ``LMTD_ou_rated``
           - 6.5 K
           - 1,385 W/K
         * - Outdoor airflow ``dV_fan_a_rated``
           - 1.00 m³/s
           - 0.0864 × kW + 0.2208
         * - Outdoor fan ``E_fan_rated``
           - 100 W
           - 60 Pa at 60 % fan efficiency
         * - Tank exchanger ``LMTD_tank_hx_rated``
           - 4.0 K
           - 2,250 W/K
         * - Tank water ``m_dot_w_rated``
           - 0.43 kg/s
           - The water gains 5 K

   .. tab-item:: GSHPB

      .. list-table::
         :header-rows: 1
         :widths: 47 17 36

         * - Size and its argument
           - Value
           - Rule
         * - Displacement ``V_cmp_ref``
           - 50.6 cm³
           - 5.62 cm³ per kW with R290
         * - Rated speed ``rps_rated``
           - 67.0 rev/s
           - Delivers ``hp_capacity`` at the rating point
         * - Loop exchanger ``LMTD_ground_rated``
           - 6.5 K
           - 1,385 W/K
         * - Loop flow ``ground_flow_ref_lpm``
           - 34.6 L/min
           - The liquid changes by 3 K
         * - Loop pump ``E_pmp``
           - 192 W
           - 21.3 W per kW
         * - Boreholes ``N_1``, ``N_2``, ``H_b``
           - 1 × 1 × 200 m
           - At most 50 W per metre
         * - Tank exchanger ``LMTD_tank_hx_rated``
           - 4.0 K
           - 2,250 W/K
         * - Tank water ``m_dot_w_rated``
           - 0.43 kg/s
           - The water gains 5 K

   .. tab-item:: WSHPB

      .. list-table::
         :header-rows: 1
         :widths: 47 17 36

         * - Size and its argument
           - Value
           - Rule
         * - Displacement ``V_cmp_ref``
           - 50.6 cm³
           - 5.62 cm³ per kW with R290
         * - Rated speed ``rps_rated``
           - 50.9 rev/s
           - Delivers ``hp_capacity`` at the rating point
         * - Source exchanger ``LMTD_water_rated``
           - 6.5 K
           - 1,385 W/K
         * - Source flow ``dV_b_f_lpm``
           - 32.3 L/min
           - The water changes by 3 K
         * - Source pump ``E_pmp``
           - 192 W
           - 21.3 W per kW
         * - Coil length ``H_b``
           - 200 m
           - At most 50 W per metre, not below 200 m
         * - Tank exchanger ``LMTD_tank_hx_rated``
           - 4.0 K
           - 2,250 W/K
         * - Tank water ``m_dot_w_rated``
           - 0.43 kg/s
           - The water gains 5 K

Loop flow and boreholes are sized for three quarters of ``hp_capacity``, the heat
from the source at the rating point. An airflow is also the fan's largest one
unless you give a larger (``dV_ou_fan_a_max``, ``dV_iu_fan_a_max``; ASHPB:
``dV_fan_a_max``); the fan modulates down to 15 % of it. The compressor turns at
15 to 120 rev/s, or up to 1.5 × ``rps_rated`` where that is more.

:doc:`/validation/defaults` shows the data behind each rule (*Compressor
displacement*, *Heat-exchanger conductance*, *Maximum fan airflow*). The loop
and the boreholes are derived with the default
:ref:`GSHP <gshp-defaults>`, :ref:`GSHPB <gshpb-defaults>` and
:ref:`WSHPB <wshpb-defaults>`.

To replace a size, give the constructor an argument of that name. It warns
(``UserWarning``) when the size contradicts the rest, for example a borefield
above 80 W/m or a loop flow that is laminar in the U-tubes. The model carries
each size under the same name.

.. dropdown:: Read the sizes off a model: a GSHP of 30 kW
   :name: read-the-sizes

   .. code-block:: python

      from tmhp import GroundSourceHeatPump

      gshp = GroundSourceHeatPump(hp_capacity=30_000)

      print(gshp.N_1, gshp.N_2, gshp.H_b)   # 3 2 100.0  -> six 100 m boreholes
      print(gshp.ground_flow_ref_lpm)       # 115.3 L/min of 25 % ethylene glycol
      print(gshp.E_pmp)                     # 640 W
      print(gshp.UA_ground_rated)           # 6000 W/K (condensing; 4615 W/K evaporating)

What follows the refrigerant
============================

.. list-table::
    :header-rows: 1
    :widths: 32 68

    * - Quantity
      - Rule
    * - Rated compressor speed
      - Little changes: the displacement follows the fluid. Over R32, R290,
        R410A, R134a, R600a, R1234yf and R1234ze(E) it is 36–39 rev/s for the
        default GSHP, 47–48 ASHP, 50–52 WSHPB, 57–60 ASHPB and 66–71 GSHPB
    * - Condensing limit ``T_cond_max``
      - 65 °C for R32, 75 °C for R290; :ref:`the chart of all fluids <reference-table>`
    * - Discharge limit ``T_dis_max``
      - 150 °C for R32, 135 °C for every other refrigerant
    * - Highest tank set point (boilers)
      - ``T_cond_max`` less the tank heat-exchanger approach at the smallest duty
        the compressor runs at: 63 °C for R32, 73 °C for R290. A higher
        ``T_tank_w_upper_bound`` is lowered to it with a ``UserWarning``. The
        layered tanks of the GSHPB, and ``condensing_limit_control="stop"``, end
        at the approach of the nameplate duty, 7.0 K: 58 °C and 68 °C

:doc:`/tutorials/swap-refrigerant` compares the fluids in one machine, and
:doc:`/results/operating-limits` explains the limits.

What is on by default
=====================

These defaults describe how a real unit behaves at the edges of its range.

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 18 45 37

    * - Behaviour
      - Default
      - Change it with
    * - Compressor envelope
      - A point beyond the pressure-ratio, discharge or condensing limit does not
        run. The unit gives the :ref:`smaller duty that fits <capacity-binding>`,
        or stays off
      - ``PR_cycle_max``, ``T_dis_max``, ``T_cond_max``; ``x_suction_min`` below 1
        :ref:`cools the suction <suction-cooling-option>` to hold ``T_dis_max``
    * - Speed floor
      - No on/off cycling: a request too small for ``rps_min`` leaves the unit off
        and the :doc:`request unmet </results/failure-reasons>`
      - ``rps_min``
    * - Frost and defrost
      - :ref:`ASHP heating <ashp-frost>` and the :ref:`ASHPB <ashpb-frost>` lose
        capacity at and below 5 °C outdoors, at 84 % relative humidity
      - ``defrost=None``; ``RH_out``, ``RH_out_schedule``
    * - Dynamic borehole
      - GSHP and GSHPB resolve the
        :doc:`heat capacity of liquid, pipe and grout </concepts/shared/ground-response>`
      - ``borehole_dynamics=False``
    * - Loop liquid
      - 25 % ethylene glycol in the GSHP and GSHPB, water in the WSHPB, kept
        :ref:`3 K above freezing <source-fluid>`: −8.0 °C and 3 °C
      - ``source_fluid``
    * - Tank thermostat
      - In a dynamic run a boiler
        :ref:`heats between two tank temperatures <time-step-and-thermostat>`,
        with no minimum run or rest time
      - ``T_tank_w_lower_bound``, ``T_tank_w_upper_bound``, ``min_on_time_s``,
        ``min_off_time_s``, ``hp_on_schedule``

What does not follow the capacity
=================================

These defaults describe an installation, not a machine. Check them when your
case is far from the default size.

.. list-table::
    :header-rows: 1
    :widths: 40 60

    * - Quantity
      - Default
    * - Tank volume (``r0``, ``H``)
      - 151 L (ASHPB), 101 L (GSHPB, WSHPB)
    * - Thermostat band
      - 60–65 °C (ASHPB), 55–65 °C (GSHPB, WSHPB)
    * - Hot water and mains
      - 40 °C at the tap, 15 °C mains
    * - Ground (GSHP, GSHPB)
      - 16 °C undisturbed, 2.0 W/(m K), boreholes 6 m apart, one U-tube in a
        160 mm borehole
    * - Superheat and subcooling
      - 5 K and 3 K (ASHP, GSHPB), 5 K each (GSHP, ASHPB, WSHPB). The superheat
        holds at every operating point (:ref:`fixed-superheat`)
    * - Room air when ``T_a_room`` is not given (ASHP, GSHP)
      - 27 °C, the cooling rating condition; give ``T_a_room`` for heating
    * - Room humidity in cooling when ``RH_room`` is not given (ASHP)
      - :ref:`47 % <ashp-default-room-humidity>`, that of 27 °C dry bulb and
        19 °C wet bulb; ``RH_room=0`` is a dry coil

When you know more
==================

Replace a default with what the manufacturer publishes: the rating-point LMTD of
a heat exchanger, a catalogue airflow, or factors on the compressor maps as
``compressor_scale`` (:doc:`/tutorials/calibrate-compressor`). The
:doc:`validation </validation/index>` builds each unit from its catalogue in this
way. :doc:`/concepts/scope-and-limits` lists what the models leave out.
