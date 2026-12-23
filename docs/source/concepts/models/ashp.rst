.. rst-class:: model-theory

===========
ASHP theory
===========

.. |ashp| raw:: html

   <span class="glossary" data-term="ashp">ASHP</span>

For a working example and the main inputs, see the :doc:`ASHP guide </models/ashp>`.

Overview
========

|ashp| (air-to-air), the class ``AirSourceHeatPump``, solves a refrigerant
cycle between an outdoor coil and an indoor coil. Use ``Q_r_iu`` for the requested heat rate in watts.
Both air temperatures are in °C.

Source-side mechanics
=====================

Outdoor coil with variable-speed fan and an ε-NTU air-side heat
exchanger — the shared air-source environmental-side model.

.. _ashp-fan-control:

Fan flows: the point of least power
===================================

The model has no fan controller. At each call it searches the two approach
temperatures for the operating point of least total electrical input
(compressor and both fans) that carries the duty; each coil's air flow
follows from its approach, inside the fan's flow limits. The search stops
within 0.1 W of that input. Where no point carries the duty it ranks by the
shortfall instead, and on the minimum speed by the input per unit of heat.
A real unit runs the indoor fan at the step its user
selects and the outdoor fan on its controller's map, so the result is close
to the best the fans can do in this model, not a prediction of a
controller.

How much rides on it, for the default 4 kW unit (cooling at 35 °C outdoor and
a 27 °C room at the default 47 % humidity, heating at 7 °C outdoor and a 20 °C
room). The search runs the indoor fan at its largest flow, 0.232 m³/s, in three
of the four cases. In heating at 2 kW it stops at 0.229 m³/s, where the total
input is within 0.1 W of the input at the largest flow, inside the tolerance of
the search:

.. list-table:: System COP by fan flow
   :name: ashp-fan-cop
   :class: fan-flow-cop
   :header-rows: 1
   :widths: 40 15 15 15 15

   * - Fan flows
     - Cooling 2 kW
     - Heating 2 kW
     - Cooling 4 kW
     - Heating 4 kW
   * - Least power (the model)
     - 5.28
     - 5.59
     - 4.29
     - 4.72
   * - Indoor fan held at 70 % of its largest flow
     - 5.00
     - 5.36
     - 4.05
     - 4.18
   * - Indoor fan held at 50 %
     - 4.72
     - 4.90
     - 3.62
     - 3.54
   * - Both fans held at their largest flow
     - 5.00
     - 5.07
     - 4.29
     - 4.65

With the indoor flow at half, the COP is 11 % and 12 % lower at half load and
16 % and 25 % lower at nameplate load: the coil needs a larger temperature
difference to carry the duty, and the compressor pays for it. In cooling the
colder coil also takes more water out of the air, and the latent heat makes up
part of the lost flow. Holding both
fans at full flow costs 5 % and 9 % at half load — the outdoor fan draws
more than the compressor saves — and at most 1.6 % at nameplate load. At half
the indoor flow the unit no longer carries its nameplate in heating: its coil
gives 3.98 kW (refrigerant side), and the figure in that row is at that duty.
A fan is held at one flow with equal limits:

.. code-block:: python

   from tmhp import AirSourceHeatPump

   largest = AirSourceHeatPump().dV_iu_fan_a_max
   low_fan = AirSourceHeatPump(dV_iu_fan_a_min=0.5 * largest, dV_iu_fan_a_max=0.5 * largest)

**Rated conditions and use.** A capacity table or a certified rating is
measured at an indoor airflow the manufacturer declares, and the catalogue
comparison of :doc:`/validation/index` gives the model that published airflow
as the indoor fan's largest flow. The indoor fan at its largest flow is
therefore the condition the catalogues were measured at: that comparison is
like with like. In use the indoor fan runs at the step its user selects, or at
what an automatic setting picks, and the COP falls as the rows above show. The
outdoor fan is the unit's own to control in either case, and the search slows
it with the load as a controller does (0.61 to 0.43 m³/s from nameplate to
half load in cooling).

**Fan power.** Each fan's rated power is stated at its rated flow, which is
also its largest flow unless ``dV_*_fan_a_max`` is given. The default
fan curve draws 0.998 of the rated power at the rated flow and less below it.
The rated power is the rated flow times
``dP_*_fan_rated`` over ``eta_*_fan_rated`` (60 Pa and 0.6 when not given), or,
where a catalogue gives the fan's power in watts, ``E_iu_fan_rated`` /
``E_ou_fan_rated`` as given. A power and a pressure or efficiency for the same
fan are refused: the two would give two rated powers. A motor rating
("Fan Motor (W)") is the most the motor draws, at the largest external static
pressure it is rated for, so as a rated power it is an upper bound.

.. code-block:: python

   from tmhp import AirSourceHeatPump

   # LG KSSJB481A indoor unit, 1,765 CFM and a 400 W fan motor
   unit = AirSourceHeatPump(dV_iu_fan_a_rated=0.833, E_iu_fan_rated=400.0)

For a seasonal figure of a unit whose fan setting is known, hold the fan
there; where it is not, the model's figure is the favourable end of what the
fan setting leaves open. The flow limits are constructor arguments, so a
single call cannot set its own room airflow: for a building simulation that
knows the room airflow of each hour, build one model for each airflow.

.. _ashp-air-density:

Air density
===========

A fan moves a volume of air and a coil exchanges heat with a mass of it. Both
coils take the density of the air they draw in — outdoor air at ``T0`` for the
outdoor coil, room air at ``T_a_room`` for the indoor coil — as dry air at one
standard atmosphere (:func:`tmhp.air_properties.air_density`):

.. list-table::
   :header-rows: 1
   :widths: 30 14 14 14 14 14

   * - Inlet air [°C]
     - −25
     - −7
     - 15
     - 27
     - 35
   * - Density [kg/m³]
     - 1.422
     - 1.326
     - 1.225
     - 1.176
     - 1.145

The airflows the model reports and accepts (``dV_ou_a``, ``dV_iu_a``, the fans'
rated flows and limits) are volumes at the coil inlet, so the air mass flow of a
coil is ``air_density(T_in) * dV`` and its heat capacity rate
``c_a * air_density(T_in) * dV``. That one mass flow carries the coil's NTU,
the outlet temperature and the fan heat, so within a row

.. code-block:: text

   c_a * rho(T_in) * dV * (T_out - T_in) = heat from the refrigerant + fan power

holds on each coil (``Q_ref_ou``, ``E_ou_fan`` on the outdoor side;
``Q_ref_iu``, ``E_iu_fan`` on the indoor side; the refrigerant heat is negative
where the coil is the evaporator). ``Q_a_iu_in`` / ``Q_a_iu_out`` and the air
exergy flows use the same mass flow. On a wet indoor coil
(:ref:`ashp-wet-coil`) the left-hand side is the sensible part only: the
air's temperature change carries the coil's sensible heat and the fan power,
``-Q_room_sensible [W]``, and the refrigerant takes up the latent heat
``Q_iu_latent [W]`` besides (default 4 kW unit, 35/27 °C, 50 % room humidity:
−3 217.9 W on the air, of which 23.1 W of fan heat, and 759.0 W latent for
the 4 000 W the refrigerant takes up). A row averaged over frost keeps the
identity on the indoor side. On its outdoor side the coil's part holds
(``T_ou_a_mid`` with ``Q_ou_sensible [W]``), and the fan's does not: the
fan's power and the coil's heat are averaged differently
(:doc:`/concepts/shared/frost`).

At a fixed fan volume flow, cold outdoor air therefore carries more heat
capacity than standard air at 15 °C (1.225 kg/m³): 16 % more at −25 °C, 6.5 %
less at 35 °C. Room air
is 2 to 5 % lighter than that standard air (20 to 30 °C). For the default unit
against the same model with that standard air on both coils:

- **Heating.** The outdoor coil gains air mass in the cold (below 0 °C the
  evaporating temperature is 0.2 to 0.3 K higher at nameplate capacity,
  0.15 K at half load) and the indoor coil loses 1.7 % at a 20 °C room (the
  condensing temperature is 0.2 to 0.25 K higher at nameplate capacity, about
  0.1 K at half load). The two nearly cancel: the COP is 0.1 % lower at
  7 °C / 20 °C at nameplate capacity and at most 0.4 % higher down to −15 °C,
  at nameplate capacity or half load.
- **Cooling.** Both coils move warm, lighter air. At 35 °C outdoors and a
  27 °C room the evaporating temperature at nameplate capacity is 0.2 K lower
  and the COP 1.8 % lower (1.7 % at half load); at a 30 °C room the COP at
  nameplate capacity is 1.9 % lower, 2.4 % at 45 °C outdoors (room humidity at
  its default).
- **Ceiling.** The largest duty the indoor coil carries inside the approach
  bounds (``dT_approach_bounds``) falls with the room-air density, by 1.3 % at
  a 20 °C room. It is the heating ceiling of the default unit in mild
  weather: at 7 °C / 20 °C, 189 % of its nameplate
  (``capacity_binding == "cycle"``).

The volume flows are the fan's actual flows at the coil inlet. Rating airflows
are commonly quoted as standard air (1.204 kg/m³, the mass flow divided by that
density); at 20 °C the two are the same number, at a 27 °C room the actual flow
is 2.4 % larger and at 35 °C outdoors 5 % larger. Pass the actual flow when the
difference matters.

What stays on the volume flow: the coil conductance follows the fan's volume
flow (``UA_rated * (dV / dV_ref) ** n``), and the fan power follows its curve
in the volume flow at the rated static pressure. The fan laws give a pressure
rise, and so a fan power, proportional to the air density at a fixed volume
flow; that is not applied. Applied, it would add 16 % to the outdoor fan's
power at −25 °C, which is 0.35 to 0.52 % of the total input, and
take 0.38 to 0.43 % off the total input at 35 °C. Humidity is left out — per cubic metre moist air
carries 0.2 to 0.4 % more sensible heat capacity than dry air at room and
summer conditions — and so is altitude (one standard atmosphere; 18 % less
density at 1 600 m).

Sink-side mechanics
===================

A zone temperature / load proxy stands in for the building. The
caller supplies indoor-unit load as ``Q_r_iu``: positive values
select cooling, negative values select heating, and zero values
represent off operation. There is no tank energy balance.

.. _ashp-indoor-airflow:

Indoor airflow
==============

The rated indoor airflow defaults to the largest airflow wall-mounted indoor
units of that capacity publish: ``0.0320 × kW + 0.1035`` m³/s for a
cooling-rated unit, 0.232 m³/s (209 m³/h per kW) at the default 4 kW
(:func:`tmhp.default_inputs.estimate_max_airflow`;
:doc:`/validation/defaults`, *Maximum fan airflow*).
``indoor_unit_type="floor_standing"`` selects that class instead. Pass
``dV_iu_fan_a_rated`` when the unit's own figure is known — a cassette or
ducted unit has no catalogue class and needs it. The rated airflow is also the
fan's largest airflow unless ``dV_iu_fan_a_max`` is given.

The airflow decides the supply-air temperature and, through the indoor coil's
approach, most of the temperature lift. At the default a unit delivering its
nameplate capacity supplies air at 34 °C in heating a 20 °C room and at 15 °C
in cooling a 27 °C room at the default humidity, with the refrigerant saturated
16 K and 14 K from the room air. In cooling the air changes temperature less,
because part of the duty is latent heat. The indoor fan draws about 0.6 % of the
nameplate capacity at rated flow, both fans together 1.3 to 2.1 %.

Because the fan power is small against the compressor's, the least-power
operating point keeps the indoor fan at its largest airflow, to the tolerance
of the search, from nameplate down to half load (:ref:`ashp-fan-control`).
Below that, in heating, the compressor's input is small enough for the fan's
to count, and the search turns the fan down: for the default unit at 7 °C
outdoor and a 20 °C room, to 85 % of its largest airflow at 1.5 kW. The
supply-air temperature therefore approaches the room temperature at part load.
A unit that slows its fan for comfort is described with ``dV_iu_fan_a_max``.

.. note::

   The approach-temperature search domain (``dT_approach_bounds``) is 1 to
   30 K. A default unit runs its indoor coil 12 to 24 K from the room air at
   nameplate capacity, depending on its size (2 to 30 kW), so at the rating
   points the box is not what limits it. In mild weather it is: at 7/20 °C
   the delivered heat of a default unit is capped by the indoor coil at its
   largest airflow and the widest approach (``capacity_clamped == "max"``,
   ``capacity_binding == "cycle"``), at 189 % of the nameplate at 4 kW, 155 %
   at 8 kW and 137 % at 15 kW; a larger unit moves less air per kW.

.. _ashp-wet-coil:

Wet indoor coil (cooling)
=========================

In cooling the indoor coil is a wet coil. Where it runs below the room air's
dew point it condenses water, and the coil heat is sensible plus latent:

.. code-block:: python

   from tmhp import AirSourceHeatPump

   ashp = AirSourceHeatPump()
   row = ashp.analyze_steady(Q_r_iu=4000, T0=35.0, T_a_room=27.0, RH_room=0.5)

   row["Q_ref_iu [W]"]                # 4000: what the refrigerant takes up
   row["Q_iu_sensible [W]"]           # 3241
   row["Q_iu_latent [W]"]             # 759
   row["SHR_iu [-]"]                  # 0.81
   row["m_dot_iu_condensate [kg/s]"]  # 3.08e-4 (1.1 kg/h)
   row["Q_room_sensible [W]"]         # 3218: sensible, less the indoor fan's 23 W
   row["w_iu_a_out [kg/kg]"]          # 0.01007 (room air: 0.01120)
   row["RH_room_source"]              # "given"

``RH_room`` is the relative humidity of the room air as a fraction (0–1) at
``T_a_room`` and one standard atmosphere;
:meth:`~tmhp.AirSourceHeatPump.max_capacity` takes the same argument and
``analyze_dynamic`` a ``RH_room_schedule``.

.. _ashp-default-room-humidity:

**The default is 47 %.** Where no room humidity is given (``None``), a cooling
point is solved at a relative humidity of 0.47
(``tmhp.standard_conditions.RH_ROOM_COOLING_DEFAULT``). It is that of the
indoor air of the standard rating condition for air-to-air cooling, 27 °C dry
bulb and 19 °C wet bulb at 101 325 Pa (EN 14511-2:2022, Table 4). The relative
humidity is held, not the humidity ratio, so the water in the air follows the
room temperature: 10.5 g/kg at 27 °C, 8.8 g/kg at 24 °C. A row reports the
humidity it was solved at as ``RH_room [-]`` and where it came from as
``RH_room_source`` (``"given"`` or ``"default"``). The default describes the
rating condition, not a room: give the humidity of the room where it is known.
``RH_room=0``, air without water vapour, is the dry coil, with all of the coil
heat sensible.

Heating does not read ``RH_room`` (the indoor coil is the condenser there),
nor does an off point. A schedule holds one
entry per step (a list, an array or a Series). Only the cooling steps are
read, each as ``RH_room`` is: a cooling step whose entry is not a number in
0–1 stops the run with a ``ValueError`` that names the step, and what a
heating or an off step holds — a missing value, say — is not looked at.

The coil is the apparatus-dew-point / bypass-factor coil, the family
EnergyPlus uses for DX cooling coils, written so that it reduces to the dry
coil. It is also the classic wet-coil analysis — the heat driven by the
difference between the air's enthalpy and that of saturated air at the
surface, with the coil-side resistance entering through the slope of the
saturated-air enthalpy (Threlkeld, 1970; Braun, Klein & Mitchell, 1989) —
with the refrigerant-side resistance set to zero, so that the surface is at
the evaporating temperature.

With room air at :math:`T_{in}`, :math:`w_{in}`, the evaporating
temperature :math:`T_e`, the air heat capacity rate :math:`C` and the
effectiveness :math:`\varepsilon = 1 - e^{-UA/C}` of the dry coil,

.. math::

   Q_s = C\,\varepsilon\,(T_{in} - T_e), \qquad
   Q_l = C\,\varepsilon\,\frac{h_{fg}}{c_a}\,\max\bigl(0,\; w_{in} - w_{sat}(T_e)\bigr),

and the refrigerant takes up :math:`Q_s + Q_l` (``Q_ref_iu [W]``). The air
leaves the coil at :math:`T_{in} - \varepsilon\,(T_{in} - T_e)` and
:math:`w_{in} - \varepsilon\,\max(0,\, w_{in} - w_{sat}(T_e))`: on the straight
line from the room state to saturated air at the coil, a fraction
:math:`\varepsilon` of the way. A wet coil is therefore the dry coil with its
driving temperature difference enlarged by
:math:`(h_{fg}/c_a)\,\max(0,\, w_{in} - w_{sat}(T_e))`
(:func:`tmhp.heat_exchanger.wet_coil_latent_difference`); where the coil is at
or above the room's dew point that term is zero and the coil equation is the
dry coil's. The airflow that carries the duty, the two approach temperatures
and the capacity ceiling are solved as before, with that driving difference.

That statement is about the coil equation, not about every result. The
searches around it treat a request the fans' smallest airflows refuse
differently where the room air holds water vapour (*the two ends of the
operating range*, below), also where none condenses: the default 4 kW unit
answers a cooling request of 1 150 W at 0 °C outdoor and a 27 °C room with 0 W
and ``"cycle_invalid"`` at ``RH_room=0``, and with 0 W and
``"hx_not_converged"`` at ``RH_room=0.02`` (the fans'
smallest airflows refuse it from below), while 1 160 W runs — with no latent
heat either way, the coil at −1.5 °C being far above that room's dew point of
−24 °C.

What the model assumes:

- **The surface is at the refrigerant saturation temperature.** The dry coil
  already works that way through its overall ``UA``; the wet coil keeps it, so
  condensation starts where the evaporating temperature — not a warmer fin
  surface — reaches the dew point. ``UA`` is therefore the coil's effective
  air-side conductance: the refrigerant-side, tube and fin resistance that
  would put the surface above :math:`T_e` is not modelled. A catalogue cannot
  pin that resistance: the published sensible
  heat ratio fixes the air side only, and what the resistance does — a lower
  evaporating temperature — shows only in the COP, where it cannot be told
  apart from the compressor's efficiency. Leaving it out runs the evaporating
  temperature slightly high and the COP slightly high by a nearly constant
  factor, which a compressor calibration to the same catalogue takes up in
  its efficiency multiplier. :func:`tmhp.calibrate_compressor` solves the rows
  of a water-heating catalogue by default; an air-to-air catalogue needs an
  adapter that solves its rows, passed as ``adapter``, and the library has
  none. On the 180 Daikin cooling rows, a
  refrigerant side of a fifth of the coil's resistance at the default ``UA``
  lowers the evaporating temperature by 0.3–0.9 K (0.5 K on average) and the
  COP by 0.7–3.2 % (1.6 % at the median); one factor per unit leaves 0.2 % on
  average (1.3 % at most). With the ``UA`` solved instead from each row's
  published ratio the same resistance lowers the COP by 1.5–12.9 % (5.3 % at
  the median) and one factor per unit leaves 0.8 % (3.3 % at most): the
  larger the resistance, the more that take-up is an approximation. (The
  factor here is one on the COP; the calibration's multiplier acts on the
  compressor alone.)
- **The same ``UA`` wet and dry.** No wet-surface enhancement and no change of
  fin efficiency; ``UA_iu_rated`` and its airflow law are those of the dry
  coil. The default, 0.16 W/K per W of nameplate, is a fixed ratio to the
  capacity, chosen because the indoor-coil data do not agree on an approach
  law; it was not derived for a wet coil.
- **Lewis number 1.** Heat and water vapour are transferred with the same
  effectiveness, which is what puts the leaving air on the straight line.
- **Leaving air no wetter than saturated.** The saturation curve is convex,
  so for a room close to saturation, or a coil far below the dew point, the
  straight line passes above it. The leaving air is then put on the curve at
  the same enthalpy — as the DX cooling coil of EnergyPlus corrects a
  supersaturated outlet (``CalcDoe2DXCoil``; the coil is the
  apparatus-dew-point / bypass-factor coil of its Engineering Reference): the
  total heat and the airflow are unchanged, the supply
  air is warmer and drier than on the line and more of the heat is latent
  (:func:`tmhp.heat_exchanger.saturated_leaving_state`). The default unit at
  35/27 °C reaches it at its capacity ceiling from 80 % room humidity, and at
  the nameplate duty only above 95 %.
- **Condensate leaves at the coil temperature**, and :math:`h_{fg}` is the
  latent heat of water at :math:`T_e` (CoolProp, IAPWS-95: 2 477 kJ/kg at
  10 °C). Below the triple point (0.01 °C) the vapour deposits as frost and
  :math:`h_{fg}` is the latent heat of sublimation, the heat of vaporisation
  at the triple point plus the heat of fusion, 333.55 kJ/kg: 2 834 kJ/kg
  (:func:`tmhp.heat_exchanger.surface_latent_heat`; it changes by less than
  0.2 % down to −40 °C). The sensible cooling of the vapour that condenses is
  left out (about 1 % of the latent heat).
- **Dry-air heat capacity and density** for :math:`C`, as everywhere in the
  air-side models (`Air density`_); :math:`w_{in}` and :math:`w_{sat}` are
  CoolProp humid-air values at 101 325 Pa.
- **No frost layer on the indoor coil.** A coil below 0.01 °C takes water out
  as frost (:math:`w_{sat}` over ice, the heat of sublimation), and the frost
  is not followed further: it does not grow, insulate or block the coil. With
  the default coil the refrigerant evaporates below 0.01 °C on only eight
  cooling rows of the validation, all low-ambient Fujitsu rows (−10 to 0 °C
  outdoor, shown but not scored).

.. list-table:: Default 4 kW unit, 35 °C outdoor, 27 °C room, 4 kW coil heat
    :name: ashp-cooling-balance
    :header-rows: 1
    :widths: 12 12 12 14 12 12 12 14

    * - ``RH_room``
      - Dew point [°C]
      - Tₑ [°C]
      - Sensible / latent [W]
      - ``SHR_iu``
      - Condensate [kg/h]
      - ``E_tot`` [W]
      - ``cop_sys``
    * - 0, 0.3
      - – / 8.0
      - 10.8
      - 4000 / 0
      - 1.00
      - 0
      - 997
      - 3.99
    * - 0.4
      - 12.3
      - 11.7
      - 3790 / 210
      - 0.95
      - 0.31
      - 972
      - 4.09
    * - 0.47 (default)
      - 14.7
      - 13.2
      - 3402 / 598
      - 0.85
      - 0.87
      - 927
      - 4.29
    * - 0.5
      - 15.7
      - 13.9
      - 3241 / 759
      - 0.81
      - 1.11
      - 909
      - 4.37
    * - 0.6
      - 18.6
      - 16.0
      - 2730 / 1270
      - 0.68
      - 1.86
      - 854
      - 4.66
    * - 0.7
      - 21.1
      - 17.9
      - 2253 / 1747
      - 0.56
      - 2.56
      - 805
      - 4.94
    * - 0.8
      - 23.3
      - 19.7
      - 1807 / 2193
      - 0.45
      - 3.22
      - 760
      - 5.23

At a fixed total duty a wetter room needs a smaller temperature difference at
the coil, so the evaporating temperature rises — while less of the duty is
sensible cooling. In this example the electrical input falls with it (997 W
dry, 909 W at 50 %), as it does on 179 of the 180 Daikin catalogue rows; on
the other one the coil stays dry
(:doc:`/validation/ashp-parity`, *Cooling and latent load*). That is what these
conditions give, not a rule. Where the pressure ratio is on its floor a warmer
evaporator lifts the condensing temperature with it, and the input can rise:
a 2.5 kW unit delivering 2 kW at 15 °C outdoor and 35 °C room draws 248.9 W
dry (``RH_room=0``) and 251.0 W at 90 % room humidity.

By default (``request_basis="total"``), ``Q_r_iu`` specifies the total heat
removed by the indoor coil. If a zone model supplies the room's net
sensible load, pass that load directly as ``Q_r_iu`` with
``request_basis="sensible"``. The model accounts for the indoor fan's heat
and any latent cooling when it finds the required coil duty. See the
:ref:`worked example <ashp-sensible-request>` for both settings.
Use ``Q_room_sensible [W]`` for the zone's air heat balance and
``m_dot_iu_condensate [kg/s]`` for its moisture balance.

**The two ends of the operating range** move with the humidity, because the
coil carries more at a given evaporating temperature:

- *The ceiling.* ``max_capacity(..., RH_room=...)`` is the ceiling of the wet
  coil, and a request above it runs there (``capacity_clamped == "max"``,
  ``Q_unmet [W]``). An indoor coil that sets the ceiling of the dry model sets
  a higher one wet: with ``UA_iu_rated=150`` the default unit delivers
  3 465 W dry at 35/27 °C, 5 929 W at the default room humidity (the coil at its
  largest airflow and widest approach in both) and 7 127 W at 80 %, where the
  compressor's speed binds instead. The ceiling is found by the same search
  as the dry one, on the duty; where the least-lift point of a duty names no
  limit of the machine the search starts it again from other approaches and
  looks above it before it settles, so that a point it merely failed to find
  is not reported as the ceiling. A fan held at one flow, or with a narrow
  range, cannot leave its largest airflow the way the least-lift point
  assumes; where that point is refused by the fans' smallest airflows the
  duty is solved by the ordinary search before it counts as refused (default
  unit with its outdoor fan held at its largest flow, 15 °C outdoor and a
  saturated 35 °C room: 13.68 kW, the outdoor coil at its widest approach).
  Where the search finds no duty at all, the duty the low-load search of the
  same condition ends on (next item) runs, and the ceiling is searched
  upwards from it. And where a unit with a fan held at one flow runs flat out
  on the pressure-ratio floor, the ceiling is what the ordinary search
  delivers there, 1 to 1.5 % above the least-lift point: the outdoor approach
  asked for no longer moves the condensing temperature but still sets the
  subcooling (10 kW unit with its indoor fan held, −10 °C outdoor and a
  saturated 35 °C room: 35.43 kW against 34.99 kW).

  A request equal to the ceiling is delivered the ceiling: ``Q_ref_iu [W]`` is
  the ``Q_max [W]`` that ``max_capacity`` reported with the same ``RH_room``
  (to rounding) and ``Q_unmet [W] == 0``. How the row is labelled depends on
  which search answered it. Where the search of the request itself delivers
  that duty the row is an ordinary one (``capacity_clamped`` is ``None``; 33
  of the 180 conditions below). Where it does not, the row is the ceiling's
  own state, re-solved, with ``capacity_clamped == "max"`` and
  ``capacity_binding`` naming the limit (default 10 kW unit at 46 °C outdoor
  and a 27 °C room at 24 %: 13,528.23 W with
  ``capacity_binding == "condensing_temperature"``). That second answer is
  also given to a request that is under the ceiling by no more than 0.1 %
  and that the search of the request does not
  deliver. That search starts from the request's own least-lift point,
  solved to a looser tolerance than the ceiling's, and close under the
  ceiling it reads the request as beyond the limit, or as short of it flat
  out, where the ceiling search has verified an operating point. On default
  units of 2 to 10 kW (180 conditions: 20 to 46 °C outdoor, 20 to 32 °C room,
  30 to 80 %) the requests it does not deliver reach from 0.0007 % to
  0.006 % of the ceiling under it, at 147 of the conditions; every request
  0.01 % under is delivered as asked. The 0.1 % is the width the ceiling
  itself is searched to (``rel_tol`` of ``max_capacity``): the search does
  not tell duties that close apart, so the unit is run at the one it
  verified. Such a row delivers more than was asked, by at most that 0.1 %
  (0.006 % in those conditions). A request the search delivers is not
  touched, whatever its distance from the ceiling.
- *Small requests in mild weather.* At a low outdoor temperature the cycle
  sits on the pressure-ratio floor (1.5), which holds the condensing
  temperature well above the outdoor air, and each coil has to carry its duty
  at no less than its fan's smallest airflow. The evaporating temperature that
  would make room for the outdoor coil makes a wet indoor coil carry more
  than a small duty, so below some duty no pair of approaches runs
  continuously: about 1.54 kW for the default unit at 10 °C outdoor, 27 °C
  room and 80 %. A smaller
  request has no operating point and is answered with the unit off,
  ``failure_reason == "hx_not_converged"`` (a coil cannot carry so little
  inside its fan's flow range); no larger duty is run in its place. At the
  default 47 % and with the dry coil the unit runs down to 1.28 and 1.06 kW
  there, and a smaller request is off for the compressor's lowest speed
  (``"compressor_min_speed"``). At 5 °C outdoor the reason is
  ``"hx_not_converged"`` at the default humidity too, below 1.38 kW.
  Fans with a high smallest flow put that duty above twice the nameplate:
  with both at 65 % of the largest flow nothing below about 8.4 kW runs at
  15 °C outdoor and a saturated 35 °C room. The least-lift point of a request
  a little above what the unit delivers flat out can be refused the same way;
  the flat-out state — the one the ceiling search starts with, one solve —
  tells the two apart, and where it lies at or under the request the unit
  runs there, as for any request above the ceiling.

**A fan held at one flow, and what the searches can miss.** A coil whose fan
runs at one flow (``dV_*_fan_a_min`` equal to ``dV_*_fan_a_max``) carries a
duty at one approach temperature only. On the pressure-ratio floor the
condensing temperature is held above the outdoor air whatever approach is
asked for, so with both fans held the two coils balance in a narrow window of
duties, or at none: the 4 kW unit at 8 °C outdoor and a saturated 35 °C room
runs continuously between 14.31 and 14.34 kW only (2.5 kW unit, same
conditions: at no duty — the outdoor coil at its one flow carries at least
1.9 % more than the cycle rejects, up to the compressor's largest speed). The
two searches —
the operating point of a request and the ceiling —
sample the duty: a ladder of duties and a bisection between two that differ,
to 0.1 % for the ceiling. They use each other's verified points as
candidates — the ceiling search starts from the duty the low-load search
ends on where it found none itself, and a request the fans refuse takes the
flat-out state of the ceiling where it lies at or under it — but a window
narrower than the spacing of the samples can be missed by all of them. The caller then sees ``Q_max [W] == 0`` with
``binding == "infeasible"`` from ``max_capacity`` and an off row with
``failure_reason == "hx_not_converged"`` from ``analyze_steady``, although a
duty inside the window would run. A held fan can also leave a request under
the ceiling short instead of off: the row then has
``capacity_clamped == "max"`` and an unmet duty although ``max_capacity``
reports more. On a grid of 2.5, 4 and 10 kW units with the outdoor fan held
at its largest flow (162 wet conditions) no request does so at 25 or 35 °C
outdoor; at 0, 8 and 15 °C outdoor, and at 46 °C with the room at 90 %
relative humidity or more, requests up to 20 % under the ceiling are run
up to 28 % short (4 kW unit, 46 °C outdoor, saturated 27 °C room: ceiling
7,325 W, a request 0.2 % under it runs at 5,270 W). Requests within 0.1 % of
the ceiling run at it. Two ways out: leave the fan a flow range
(the default smallest flow is 15 % of the largest; a held fan is an input,
not a default), or request a duty inside the window. With fans that modulate
the duties that run are a wide band and the samples fall inside it.

A result does not depend on what was solved before it. Inside one
``analyze_dynamic`` run the searches of a wet cooling condition are
remembered — the ordinary search of a duty, the ceiling — but only as what
solving them again would give, so a step's row is the row of that step solved
alone, in any order of the steps; so is a dry step's.

  This is the wet coil's behaviour only. With ``RH_room=0``, a request that
  the fans' smallest airflows refuse on the pressure-ratio floor leaves the
  unit off there, with ``failure_reason == "cycle_invalid"``. For the default
  unit with a 27 °C room and 0 °C outdoor, 1 200 W (30 % of the nameplate)
  runs and 1 150 W is refused. With a room humidity of 20 %, the 1 150 W
  request is off for the coil (``"hx_not_converged"``) and 1 300 W runs.
  A dry request equal to the dry ceiling is answered by the dry searches:
  they run the unit up to 0.012 % under the ceiling at 42 of 60 conditions of
  the default units, and none leaves the unit off.

What it leaves out, beyond the assumptions above:

- **The catalogue comparison is not settled by it.** With the default coil
  the model's sensible heat ratio is above the published one on average and
  moves less with the size of the unit. Run at the room humidity of each row,
  the cooling COP of the Daikin rows is above the catalogue on the rows with
  the most latent load and well below it on those with the least; the dry coil
  runs them all lower
  (:doc:`/validation/ashp-parity`, *Cooling and latent load*).
- **Re-evaporation.** The water that evaporates off a wet coil while the
  compressor is off (the latent degradation of EnergyPlus) is not modelled.
- **Exergy.** ``X_a_iu_*`` are the thermal exergy of a dry air stream, with
  or without a wet coil. A moist-air exergy balance — a reference humidity
  for the dead state, the chemical exergy of the water vapour, the
  condensate — is not modelled. On a row whose coil removes water the
  refrigerant side of the indoor coil carries the latent heat and the air
  side only the temperature change, so their difference is not the coil's
  destruction (a 2.5 kW unit at 2 kW, 15 °C outdoor, 35 °C room and 90 %:
  −2.6 W). ``Xc_iu_hx [W]``, ``X_eff_iu_hx [-]`` and ``X_eff_sys [-]`` are
  therefore NaN on those rows; rows that remove no water keep their values,
  and ``RH_room=0`` gives them at every cooling point. At the default room
  humidity, 35 °C outdoor and a 27 °C room, the default 4 kW unit removes
  water at requests above 3.03 kW and below 1.46 kW, and its coil stays dry
  between them. The upper bound is 90 % of the nameplate on a 2.5 kW unit and
  55 % on a 15 kW unit.
  (``X_eff_sys [-]`` is the thermal exergy the room air gains over the
  electrical input, and is negative on the dry coil too wherever the outdoor
  air, the dead state, is colder than the room: cooling a room towards the
  dead state lowers its air's exergy.)
- **Rating and defaults.** The reference state and the default inputs are
  those of the dry coil.
- Heating humidification is not modelled. The outdoor coil in heating is a
  wet coil of its own (:ref:`ashp-wet-outdoor-coil`).

.. _ashp-wet-outdoor-coil:

Wet outdoor coil (heating)
==========================

In heating the outdoor coil is the evaporator, below the outdoor air and, at
most outdoor states, below its dew point or frost point. By default
(``outdoor_wet_coil=True``) it is solved as the wet indoor coil above is, with
the outdoor air at ``T0`` and its humidity: the heat it takes up,
``Q_ref_ou [W]``, is ``Q_ou_sensible [W] + Q_ou_latent [W]``; the water it
takes out is ``m_dot_ou_condensate [kg/s]``; the air leaves at
``w_ou_a_out [kg/kg]``, no wetter than saturated. The airflow the fans' search
picks, the approach temperatures and the heating ceiling of
:meth:`~tmhp.AirSourceHeatPump.max_capacity` are solved with the wet coil's
driving difference. ``outdoor_wet_coil=False`` solves the outdoor coil dry,
with no latent heat. Cooling is not affected: the outdoor coil is the
condenser there (``w_ou_a_in [kg/kg]`` is NaN, ``Q_ou_sensible [W]`` is the
heat it rejects).

The humidity is that of the frost correction (*Frost and defrost*, below):
``RH_out`` of the call or ``RH_out_schedule`` of the run, else the default of
the :class:`tmhp.DefrostModel`, else 84 % (also with ``defrost=None``).

The default 4 kW unit heating a 20 °C room at 4 kW, 84 % outdoor humidity,
frost and defrost included:

.. list-table::
    :header-rows: 1
    :widths: 22 13 13 13 13 13 13

    * - Outdoor
      - 7 °C dry
      - 7 °C wet
      - 2 °C dry
      - 2 °C wet
      - −7 °C dry
      - −7 °C wet
    * - :math:`T_e` [°C]
      - −0.61
      - 1.14
      - −6.17
      - −3.60
      - −14.18
      - −12.79
    * - ``Q_ou_latent [W]``
      - 0
      - 1,056
      - 0
      - 914
      - 0
      - 545
    * - Water taken out [kg/h]
      - 0
      - 1.52
      - 0
      - 1.16
      - 0
      - 0.69
    * - ``cop_sys [-]``
      - 4.45
      - 4.72
      - 2.97
      - 3.33
      - 2.59
      - 2.73
    * - Ceiling, ``max_capacity`` [kW]
      - 7.55
      - 7.55
      - 5.70
      - 6.05
      - 5.08
      - 5.34

Below the triple point of water (0.01 °C) the water deposits as frost and the
latent heat is that of sublimation (2 834 kJ/kg,
:func:`tmhp.heat_exchanger.surface_latent_heat`). The coil equation takes the
frost out of the air and stops there: the frost layer, its growth and the
defrost are the frost correction's, which multiplies the frost-free cycle of
the wet coil as it multiplied that of the dry one. The two do not count the
same thing twice (:mod:`tmhp.defrost` checks it against the catalogues). As on the
indoor coil the surface is at the evaporating temperature; a real fin surface
is warmer, takes water out only from more humid air and takes out less, so
the latent heat here is an upper bound for the same ``UA``. ``UA``, the
reference state and the default inputs are those of the dry coil, and the
outdoor-air exergy flows are those of a dry air stream: on a wet row
``Xc_ou_hx [W]`` includes the latent heat the refrigerant takes up and
overstates the coil's destruction.

.. _ashp-part-load:

Part load: the bottom of the range and unmet load
=================================================

The compressor modulates between ``rps_min`` and ``rps_max``. A request outside
what the unit delivers over that range is still answered, and the row says how.

**A request without an operating point** is not run (:mod:`tmhp.min_capacity`).
There is no minimum output set beforehand: each request is searched for an
operating point that delivers it exactly — the compressor at or above
``rps_min``, the fans inside their airflow range, the approaches inside their
bounds, the cycle inside the compressor envelope — and where there is none,
the row is the off state of the condition — no heat, no power, NaN COP, as
for a zero request — and says why:

- ``failure_reason == "compressor_min_speed"`` and ``capacity_clamped ==
  "min"`` where the compressor at its minimum speed delivers more than the
  request at every operating point the search tried; ``capacity_binding`` is
  ``"compressor"``. Another limit that refuses the request gives its own
  reason (``"discharge_temp_above_max"``, ``"hx_not_converged"``, ...).
- ``Q_unmet [W]`` is the whole request (its magnitude), ``Q_request [W]`` the
  request as asked.
- ``Q_min [W]`` is, on a ``"compressor_min_speed"`` row, the least the speed
  floor was found to deliver there: a diagnostic of the search, not a
  threshold. It is NaN on every other row.
- The COP keys and the exergy efficiencies are NaN, the exergy flows zero:
  there is neither heat nor power, and a ratio of the two has no value (zero
  would claim a unit that drew power for nothing). A COP over a run is the
  ratio of the summed heat to the summed power, which an off step does not
  change.

The search ranks a candidate on the speed floor that delivers more than the
request after every operating point of the request, and among such
candidates by the heat they deliver: it moves towards where the floor
delivers least, next to which the operating points of a small request lie.
Those are at wider approaches — a coil turned down to its fan's smallest
airflow — and their COP is lower: the default unit at 7/20 °C heating runs
1.2 kW at a COP of 5.48 with the outdoor fan at 0.106 m³/s, near its smallest
airflow of 0.092 m³/s, against 5.83 at 1.4 kW; at 35/27 °C cooling it runs
1.2 kW at 4.12 with the indoor fan at 0.038 m³/s, near its smallest airflow
of 0.035 m³/s, against 4.79 at 1.4 kW. Among the operating points of a
request the ranking is the least input, as at any load.

With frost on the outdoor coil the frost-free cycle of the frosted duty is
searched the same way, and ``Q_min [W]`` of a frosted off row is the mean the
least floor delivery makes over frosting and defrost.

At a large lift the compressor efficiency falls towards low speed, and the
compressor envelope (:doc:`/results/operating-limits`) can
refuse a point before ``rps_min`` is reached, for the discharge
temperature, which the falling efficiency drives above ``T_dis_max`` even
with the discharge-temperature control used up. The default 4 kW unit does
not reach that case at −15 to −25 °C outdoors and 20 to 27 °C indoors with
R32, R410A, R290, R134a, R407C or R1234yf (:doc:`ashpb` names boiler cases
that do). Where it happens, a request refused that way is the off row with
``failure_reason == "discharge_temp_above_max"``; no larger duty is run in
its place.

**Above the maximum capacity** the unit runs flat out
(``capacity_clamped == "max"``): ``Q_ref_iu [W]`` is the ceiling,
``Q_max [W]`` repeats it, ``capacity_binding`` names what set it and
``Q_unmet [W]`` is the part of the request that is not delivered.
``Q_request [W]`` (signed, as asked) and ``Q_unmet [W]`` are on every row, so a
schedule's unmet energy is the sum of ``Q_unmet [W]`` times the time step.

A request that is not delivered in full is also said in words:
``analyze_steady`` issues one ``tmhp.OperatingLimitWarning`` for a point that
runs at its ceiling or does not run at all (the request, what is delivered,
the limit and what removes it), and ``analyze_dynamic`` one at the end of a
run with the steps stopped or limited and the unmet energy; the totals are in
``df.attrs["operating_limits"]`` (:ref:`operating-limit-warning`).

The ceiling is the unit running **flat out**: the compressor at ``rps_max`` and
both fans at their largest airflow. A coil carries a duty with the smallest
temperature difference at its largest airflow, so this is the least lift — the
smallest pressure ratio and the coolest discharge — at which that speed's duty
is delivered; if this point is outside the compressor envelope, so is every
other approach pair delivering the duty. It is solved directly (both approach
temperatures as a fixed point, about twenty cycle evaluations), not searched
for. Where it is outside the envelope, or beyond what a coil carries inside
the approach bounds, a unit's controller holds the compressor back. The
ceiling is then the indoor coil's own limit, the largest duty it carries at
its largest airflow and widest approach, if that duty runs; otherwise it is
the duty a search below that limit finds: a ladder of smaller duties finds
one whose least-lift point is an operating point, and a bisection closes on
the limit above it, to 0.1 %. In cooling with a wet indoor coil it also tries
duties between rungs that are refused, so it can find a ceiling where no rung
runs. The search does not try every duty between its rungs, and the envelope
need not be monotone in the duty (below).

What stops the unit is in ``capacity_binding``, with the names the
water-heating models use (:doc:`/results/failure-reasons`):

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - ``capacity_binding``
     - What the next larger duty runs into
   * - ``"compressor"``
     - The speed range: the compressor is at ``rps_max``.
   * - ``"discharge_temperature"``
     - ``T_dis_max``, with the suction already as wet as the
       discharge-temperature control allows.
   * - ``"condensing_temperature"``
     - ``T_cond_max``, the highest condensing pressure of the compressor
       envelope (:doc:`/results/operating-limits`).
   * - ``"pressure_ratio"``
     - ``PR_cycle_max``.
   * - ``"cycle"``
     - A coil at its largest airflow and the widest approach the search
       admits (``dT_approach_bounds``). The compressor is clear of its own
       limits and the other fan still has a range, so the row is the
       least-power point at that duty.

The same holds below the ceiling. The envelope need not be monotone in the
duty: where the compressor is less efficient and its discharge hotter at mid
speed than flat out, a duty can be refused although a larger one runs. The
default 4 kW unit does not show this at −25 °C outdoor and a 24 °C room: it
runs every duty from 0.43 kW up to its ceiling of 3.47 kW, and a smaller
request is off with ``failure_reason == "compressor_min_speed"``. That off
row reports ``Q_min [W]`` as 0.45 kW, above the smallest duty that runs.
A request below the ceiling that is refused either runs at a smaller duty,
again with ``capacity_clamped == "max"`` and the binding that names the limit,
as the water-heating models do, or is off with a ``failure_reason``. The
smaller duty need not be the largest one that runs, and a request can be off
although a smaller duty runs. A cooling request just under the ceiling can
instead run at the ceiling, a little above the request, where the indoor coil
is solved wet (*the two ends of the operating range*, above).

.. note::

   The ceiling is not the largest heat any pair of approach temperatures
   delivers at ``rps_max``. An adiabatic compressor turns its losses into
   delivered heat, so starving a coil of air (a higher pressure ratio, a lower
   overall efficiency) can raise the heating duty by up to a tenth while the
   COP falls by up to a quarter; no unit runs its fans that way, and the
   search does not return such states.

What the off row does not contain: no standby or crankcase power is added
while the unit is off, and the indoor fan is off with the compressor.

Frost and defrost
=================

In heating, ``AirSourceHeatPump`` reports each row as the mean over frosting
and defrost of its outdoor coil: it solves the frost-free cycle at a larger
duty and applies the EnergyPlus frost adjustment at the evaporating
temperature of that cycle (:doc:`/concepts/shared/frost`).

.. _ashp-sensible-request:

A request on the room's sensible load
=====================================

By default, ``Q_r_iu`` is the heat of the indoor coil. A building simulation
hands over something else: the zone's **sensible** load, the heat its air
node has to lose or gain. The two differ by the indoor fan's heat in both
modes and, with a wet coil, by the latent heat. Asked for 4 kW as coil heat,
the default unit takes 3 218 W of sensible heat out of a 27 °C / 50 % room —
782 W short of a zone that wanted 4 kW. ``request_basis="sensible"``
asks for the room's net sensible heat instead:

.. code-block:: python

   from tmhp import AirSourceHeatPump

   ashp = AirSourceHeatPump()
   zone = dict(T0=35.0, T_a_room=27.0, RH_room=0.5)

   coil = ashp.analyze_steady(Q_r_iu=4000, **zone)   # request_basis="total", the default
   room = ashp.analyze_steady(Q_r_iu=4000, **zone, request_basis="sensible")

   coil["Q_room_sensible [W]"]   # 3218
   room["Q_room_sensible [W]"]   # 4000
   room["Q_ref_iu [W]"]          # about 5.94 kW of coil heat
   room["SHR_iu [-]"]            # 0.68 (0.81 at a coil heat of 4000 W)
   room["Q_iu_latent [W]"]       # 1914
   room["E_tot [W]"]             # 1647 (909 W for a coil heat of 4000 W)
   room["Q_request [W]"]         # 4000, on the basis the row names:
   room["request_basis"]         # "sensible"
   room["Q_unmet [W]"]           # 0.0

Use it wherever the load comes from a zone heat balance: with the zone's air
temperature as ``T_a_room``, its relative humidity as ``RH_room`` and the
sensible load as ``Q_r_iu`` (cooling positive, heating negative), the row
delivers that load to the air node. ``analyze_dynamic`` takes the same
argument for a whole run. The example below uses a cooling hour and a
heating hour. For a year of hourly loads, use the time checks in
:ref:`annual-electricity` and pass the zone humidity and sensible load
for each hour.

.. code-block:: python

   from tmhp import AirSourceHeatPump

   df = AirSourceHeatPump().analyze_dynamic(
       simulation_period_sec=2 * 3600,
       dt_s=3600,
       Q_r_iu_schedule=[4000, -3000],      # sensible room load [W]
       T0_schedule=[35.0, 7.0],           # outdoor air [°C]
       T_a_room_schedule=[27.0, 20.0],    # room air [°C]
       RH_out_schedule=[0.6, 0.8],
       RH_room_schedule=[0.5, 0.5],
       request_basis="sensible",
   )

Keep the default, ``"total"``, where the number is the coil's heat: a
catalogue's capacity before the fan's heat, a rating point, a coil load an
air-loop model has already worked out.

**What the model does.** It finds the coil duty at which the row's
``Q_room_sensible [W]`` equals the request and returns the row of that duty —
the row ``request_basis="total"`` gives for it, key for key. Only
``Q_request [W]`` and ``Q_unmet [W]`` are on the requested basis, and
``request_basis`` says which it is; ``Q_ref_iu [W]``, ``Q_max [W]`` and
``Q_min [W]`` stay coil heat. One key is added after them,
``request_solves [-]``: the number of total-basis solves the search took. In
cooling the coil carries more than the request: the fan's heat (4 023 W for
4 kW with a dry coil at 35/27 °C) and, below the room's dew point, the latent
heat that comes with the sensible cooling. In heating it carries less: the
fan's heat is part of what the room receives (3 977 W for 4 kW at 7/20 °C).
The latent heat is not a request: a zone's moisture balance takes
``m_dot_iu_condensate [kg/s]`` (or ``Q_iu_latent [W]``) from the row.

**Below the range, and frost.** ``Q_room_sensible [W]`` is read as the row
reports it. A coil duty the speed floor delivers more than is the unit off;
the search then tries the least floor delivery that trial's search found
(``Q_min [W]`` of that trial), and where the net sensible heat there is
already above the request, the answer is the off row, the whole request
unmet (300 W at 30/26 °C on the default unit). A wet coil duty the fans'
smallest airflows refuse is too small for the coil, and the search goes on
upwards from it. The indoor fan is off
with the compressor; for a zone with a continuously running fan, add that
fan's heat to the load in the zone model. In heating with frost the row is the
mean over frosting and defrost, and that mean equals the request (the
default 4 kW unit asked for 3 kW of sensible heating in a 20 °C room at
0 °C outdoor and 85 % outdoor humidity: a coil heat of 2,981 W and an
electrical input of 831 W, both means).

**At the ceiling** the row is the ceiling's — the largest coil duty the unit
delivers (``capacity_clamped == "max"``) — and ``Q_unmet [W]`` is what the
room is short of: 5.5 kW of sensible cooling in the room above (35 °C
outdoor, a 27 °C room at 50 %) returns 4,948 W with 552 W unmet, at a coil
heat of 8,029 W.
:meth:`~tmhp.AirSourceHeatPump.max_capacity` reports the net sensible heat
of that row next to ``Q_max [W]``, as ``Q_room_sensible_at_Q_max [W]``. It is
the net sensible heat at the largest coil duty, not a maximum searched over
the coil duties. On the default units that is also the largest net
sensible heat the unit has: over 444 conditions of three default units
(2.5 to 10 kW; cooling at 20–46 °C outdoor with the room at 22–30 °C, dry
and at 30–100 % humidity; heating at −15 to 7 °C), 39 coil duties each, no
duty under the ceiling moved more sensible heat than the ceiling's row.
Under the ceiling the net sensible heat does not rise with the coil duty
everywhere. Where condensation sets in, the next larger duty can take less
sensible heat (2.5 kW unit, 46 °C outdoor, room 27 °C at 65 %: 1 079 W at a
coil heat of 1 094 W, 1 059 W at 1 216 W; the one such condition of the
444). A request in such a stretch is met at one of the duties that have it;
where the trials all fall short the search goes on towards larger duties.
Where such a stretch ends the net sensible heat has a kink along the coil
duty. A search that five solves have not ended takes its steps from the
trials on each side of the request — the line through the two nearest
trials of a side, which lies along the stretch the request is on — and that
closes on a duty just beyond a kink.

**How close.** ``Q_room_sensible [W]`` equals the request to 1e-6 of it where
the first three solves reach that, which they do on a row whose coil is dry
(``RH_room=0``, a coil above the room's dew point, heating) of a unit whose
fans modulate. Otherwise the match is to 1e-4: the operating point of a wet
coil is the optimiser's, located to 0.001 K of approach and 0.1 W of input,
and the sensible share of neighbouring wet duties scatters by up to that
much; a fan held at one flow scatters a dry row by about 1e-5. A row inside
the tolerance is met, with ``Q_unmet [W]`` zero. On 2 646 requests of the
three default units (the conditions above, from 5 % to 250 % of the
nameplate) every request under the ceiling was met: 1 093 of the 1 102
dry-coil and heating rows to 1e-6 (the other nine to 9e-6), all 848 wet rows
to 1e-4 (half of them to 8e-6); the other 696 are rows at the ceiling.

**What it costs.** Every trial is a total-basis solve, and the row says how
many it took (``request_solves [-]``; a run on this basis has the column). A
dry-coil or heating request takes three (the request, a first guess from it,
one secant step), a wet one four on average, a request above the ceiling one
or two; twelve is the most a request may take, and eight the most one of
these requests took (ten among 528 requests around the kink above). Over the
same 2 646 requests the run took 3.0 times the wall time of those requests on
the total basis: 2.9 times on the dry-coil and heating rows, 5.0 times on the
wet ones (their trials are at larger duties than the request), 1.8 times at
the ceiling. A dynamic run
solves each step as ``analyze_steady`` does, in either basis, and a row does
not depend on the steps before it.

**What it does not do.**

- *A request the model answers with the unit off stays off.* Where the coil
  duty the search tries has no operating point (``failure_reason`` other than
  ``"none"``), the row is that off row with the whole request unmet; and a
  coil duty delivered short under the ceiling is reported as it is. A unit
  with a fan held at one flow has such duties (*A fan held at one flow, and
  what the searches can miss*, above); the search does not look around them.
- *A fan held at one flow can leave a request without a duty.* With the
  outdoor fan held, the operating point of neighbouring coil duties can pass
  from one indoor airflow to another, and the net sensible heat with it
  (4 kW unit, 35 °C outdoor, room 35 °C at 60 %: 1 665 W at a coil heat of
  3 571 W, 2 490 W at 3 586 W). A request between the two is answered with
  the lower row and the difference as ``Q_unmet [W]`` (7 of 2 268 requests
  of six fan-constrained 4 kW units, six of them with the outdoor fan held).
  On such a unit the ceiling's row need not have the largest net sensible
  heat either (outdoor fan held, 15 °C outdoor, saturated 35 °C room:
  2 705 W at the 13.7 kW ceiling, 2 773 W at 13.0 kW; one of 312
  conditions): a request above the ceiling's is then met where the search
  finds a duty that has it, and otherwise answered with the ceiling's row.
  ``Q_room_sensible_at_Q_max [W]`` is the ceiling row's figure there too:
  do not size such a unit's largest sensible load by it.
- *A step of the wet operating point can leave a request without a duty.*
  The operating point of a wet duty is the optimiser's, and between two
  neighbouring duties the net sensible heat can step by more than the
  tolerance (2 kW unit, 20 °C outdoor, room 32 °C at 80 %: 286.949 W at a
  coil heat of 848.7111 W, 287.056 W at 848.7114 W). A request inside the
  step is answered with the lower row and the difference — 0.05 W of 287 W
  there — as ``Q_unmet [W]``, with ``request_solves [-]`` at twelve (3 of
  251 requests from 100 to 350 W at that condition; none of the 2 646
  above).
- *A request below the unit's range is not run.* Where even the smallest
  continuous duty gives more net sensible heat than the request, the row is
  the off row with the whole request unmet, as on the total basis.

COP boundary
============

With the default ``request_basis``, ``Q_r_iu`` is the coil requirement before
fan heat, not net room delivery (`A request on the room's sensible load`_
asks for the latter).
It retains its sign convention and governs compressor speed, rated capacity,
part-load ratio and the operating-point search. ``cop_ref [-]`` remains
``Q_ref_iu [W] / E_cmp [W]``. ``Q_request [W]`` and ``Q_unmet [W]`` are on the
same basis: refrigerant-side coil heat. What the room receives is reported
under its own names — ``Q_room_sensible [W]``, the coil's sensible heat with
the indoor fan's heat counted (3 977 W of a 4 000 W dry-coil request at
35/27 °C), and, with a wet coil, ``Q_iu_latent [W]``.

The space-conditioning system metric is
``abs(Q_a_iu_out [W] - Q_a_iu_in [W]) / E_tot [W]`` — with a wet coil that
sensible difference plus ``Q_iu_latent [W]``, over ``E_tot [W]``. Both air energy
flows use the actual indoor airflow and the same outdoor reference temperature.
The final outlet already includes indoor fan heat: net cooling equals coil
duty minus indoor fan power, while net heating equals coil duty plus that
power. Do not add or subtract it a second time. The denominator includes
compressor, indoor fan and outdoor fan electricity.

``indoor_heat_direction_valid`` identifies delivery in the requested mode.
Opposite-direction transfer or zero airflow during active operation gives
NaN system COP; off operation has zero air energy flows and NaN COP.
This reporting diagnostic does not alter the coil-load solver.

In cooling (`Wet indoor coil (cooling)`_) the numerator of ``cop_sys [-]`` is
what the room air gives up in total: ``Q_room_sensible [W] + Q_iu_latent [W]``,
that is, the coil's sensible and latent heat less the indoor fan's heat. With
``RH_room=0`` it is sensible cooling only. Compare with a catalogue on the
catalogue's own capacity, indoor humidity and electrical-input boundary.
``Q_ref_iu / E_tot`` is a coil-duty COP, not the system COP; label it so where
it is used.
For a seasonal performance factor, sum actual mode-specific air delivery
times timestep duration and divide by summed system electricity times duration;
an arithmetic mean of hourly COP is a different statistic.

References
==========

Braun, J. E., Klein, S. A., & Mitchell, J. W. (1989). Effectiveness models
for cooling towers and cooling coils. *ASHRAE Transactions*, 95(2), 164-174.

Threlkeld, J. L. (1970). *Thermal Environmental Engineering* (2nd ed.).
Prentice-Hall.
