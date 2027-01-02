.. rst-class:: model-theory

===========
ASHP theory
===========

.. |ashp| raw:: html

   <span class="glossary" data-term="ashp">ASHP</span>

For each operating point, |ashp| (air-to-air) finds the refrigerant cycle that
delivers the requested heat with the least electricity for the compressor and
both fans. A request beyond the range of the unit is answered with the largest
heat the unit reaches, one below it with the unit off. The
:doc:`ASHP guide </models/ashp>` has a working example and the main inputs.

Overview
========

``AirSourceHeatPump`` finds an operating point in four steps:

#. It tries a pair of approach temperatures, one for each coil. The approach is
   the difference between the air entering a coil and the saturated refrigerant
   in it, so a pair fixes the evaporating and the condensing temperature.
#. The compressor turns at the speed at which this cycle delivers the request.
#. Each fan moves the air its coil needs to carry its heat at that approach.
#. Among the pairs that keep the compressor, the coils and the fans inside
   their limits, the pair with the least total electricity becomes the result.

The load and the air temperatures are inputs. ``Q_r_iu`` is the requested heat
in W: positive for cooling, negative for heating and zero for off. There is no
heat balance of the room or the building.

What the power and the COP include
==================================

.. list-table::
   :class: stack-narrow stack-term
   :header-rows: 1
   :widths: 30 70

   * - Result key
     - What it counts
   * - ``Q_ref_iu [W]``
     - The heat between the refrigerant and the indoor coil. ``Q_r_iu`` asks
       for this heat unless ``request_basis="sensible"`` is given.
   * - ``Q_room_sensible [W]``
     - The sensible heat the room air loses or gains, with the heat of the
       indoor fan counted.
   * - ``Q_iu_latent [W]``
     - The heat of the water that condenses on the indoor coil.
   * - ``E_tot [W]``
     - The electricity of the compressor, the indoor fan and the outdoor fan.
   * - ``cop_sys [-]``
     - What the room air loses or gains in total over ``E_tot [W]``: in
       cooling ``Q_room_sensible [W] + Q_iu_latent [W]``, in heating
       ``Q_room_sensible [W]``.
   * - ``cop_ref [-]``
     - ``Q_ref_iu [W] / E_cmp [W]``: the coil's heat over the electricity of
       the compressor alone.

- **The fan heat is counted once, by the model.** It reduces the cooling and
  adds to the heating the room receives. Do not add or subtract it again.
- **In cooling the latent heat counts.** The indoor coil condenses water out of
  the room air, which is taken at 47 % relative humidity unless ``RH_room`` is
  given (:ref:`ashp-wet-coil`). With ``RH_room=0`` the coil is dry, and
  ``cop_sys [-]`` holds sensible cooling only.
- **A catalogue COP can have another boundary.** Compare on the catalogue's own
  capacity, indoor humidity and electrical input. ``Q_ref_iu / E_tot`` is a COP
  of the coil's duty, not of the system.
- **A seasonal COP is a ratio of sums**, the delivered heat over the electricity,
  not the mean of the hourly COPs (:ref:`annual-electricity`).

``cop_sys [-]`` is NaN while the unit is off. It is also NaN when the room air
changes in the direction opposite to the requested one, which
``indoor_heat_direction_valid`` reports.

.. _ashp-part-load:

Part load: the bottom of the range and unmet load
=================================================

The compressor speed varies between ``rps_min`` and ``rps_max``, and the range of
heat this gives changes with the outdoor temperature (:ref:`operating map
<ashp-operating-map>`). Every request gets an answer, and the result says which of
three it is:

.. list-table::
   :class: stack-narrow
   :header-rows: 1
   :widths: 22 34 44

   * - The request is
     - The unit
     - The result says
   * - Inside the range
     - Delivers it.
     - ``Q_unmet [W]`` is zero.
   * - Above the largest heat
     - Runs at the largest heat.
     - ``capacity_clamped == "max"``. ``Q_max [W]`` is the heat delivered,
       ``Q_unmet [W]`` the rest and ``capacity_binding`` the limit.
   * - Without an operating point
     - Is off: no heat, no electricity, no COP (NaN).
     - ``failure_reason`` is the cause and ``Q_unmet [W]`` the whole request.
       Below the lowest speed the cause is ``"compressor_min_speed"``, with
       ``capacity_clamped == "min"``.

There is no on/off cycling below the smallest heat, and no smaller or larger
heat is run in its place. No standby or crankcase power is added while the unit
is off, and the indoor fan is off with the compressor.

A request that is not delivered in full raises one ``tmhp.OperatingLimitWarning``,
and a run gives the totals in ``df.attrs["operating_limits"]``
(:ref:`operating-limit-warning`).
:ref:`capacity-binding` explains the limits and what to change. For this
machine, ``"cycle"`` means that a coil is at its largest airflow and at the
widest approach the search admits (``dT_approach_bounds``).

.. dropdown:: Close to the smallest heat

   There is no minimum output set beforehand. Each request is searched for an
   operating point that delivers it exactly: the compressor at or above
   ``rps_min``, the fans inside their airflow range, the approaches inside their
   bounds and the cycle inside the compressor envelope. Where every point the
   search tried delivers more than the request at the minimum speed, the unit is
   off with ``"compressor_min_speed"`` (:mod:`tmhp.min_capacity`). Another limit
   that refuses the request gives its own reason, such as
   ``"discharge_temp_above_max"`` or ``"hx_not_converged"``. With R32 the default
   4 kW unit is off for the discharge temperature, whatever the request, at −35 °C
   outdoors and a 25 °C room.

   The smallest requests run at wider approaches, with a coil turned down to its
   fan's smallest airflow, and their COP is lower: the default unit at 7/20 °C
   heating runs 1.2 kW at a COP of 4.25 with the outdoor fan at 0.0925 m³/s, near
   its smallest airflow of 0.0917 m³/s, against 5.06 at 1.4 kW; at 35/27 °C
   cooling it runs 1.2 kW at 3.33 with the indoor fan at 0.038 m³/s, near its
   smallest airflow of 0.035 m³/s, against 3.83 at 1.4 kW.

   ``Q_min [W]`` of an off row is the least heat the search found at the minimum
   speed. It is a diagnostic, not a threshold: the default 4 kW unit at −25 °C
   outdoor and a 24 °C room runs every duty from 0.35 kW up to its ceiling of
   2.75 kW, a smaller request is off with
   ``failure_reason == "compressor_min_speed"``, and that off row reports
   ``Q_min [W]`` as 0.35 kW. ``Q_min [W]`` is NaN on every other row. With frost
   on the outdoor coil it is a mean over frosting and defrost.

.. dropdown:: How the largest heat is found

   The search first takes the unit flat out: the compressor at ``rps_max``
   and both fans at their largest airflow. A coil carries a duty with the
   smallest temperature difference at its largest airflow, so this is the least
   lift at which that speed's duty is delivered, with the smallest pressure
   ratio and the coolest discharge. If this point is outside the compressor
   envelope, so is every other approach pair that delivers the duty.

   Where it is outside the envelope, or beyond what a coil carries inside the
   approach bounds, a unit's controller holds the compressor back. The
   ceiling is then the indoor coil's own limit, the largest duty it carries at
   its largest airflow and widest approach, if that duty runs; otherwise it is
   the duty a search below that limit finds: a ladder of smaller duties finds
   one whose least-lift point is an operating point, and a bisection closes on
   the limit above it, to 0.1 %. In cooling with a wet indoor coil it also tries
   duties between rungs that are refused, so it can find a ceiling where no rung
   runs. The search does not try every duty between its rungs, and the envelope
   need not be monotone in the duty (below).

   Where the compressor is less efficient and its discharge hotter at mid speed
   than flat out, a duty can be refused although a larger one runs. A request
   below the ceiling that is refused either runs at a smaller duty, again with
   ``capacity_clamped == "max"`` and the binding that names the limit, as the
   water-heating models do, or is off with a ``failure_reason``. The smaller
   duty need not be the largest one that runs, and a request can be off although
   a smaller duty runs. A cooling request just under the ceiling can instead run
   at the ceiling, a little above the request, where the indoor coil is solved wet
   (*Requests near the ends of the range with a wet coil*, below).

   In mild weather the indoor coil sets the largest heating duty of a default
   unit, at its largest airflow and the widest approach (30 K,
   ``dT_approach_bounds``): at 7/20 °C, 187 % of the nameplate at 4 kW, 154 % at
   8 kW and 136 % at 15 kW, with ``capacity_binding == "cycle"``. At nameplate
   capacity the indoor coil of a default unit runs 13 to 24 K from the room air
   (2 to 30 kW), clear of that bound.

   In cold air the compressor, flat out, sets it: at −15/20 °C, 107 % of the
   nameplate at 4 kW, 105 % at 8 kW and 105 % at 15 kW, with
   ``capacity_binding == "compressor"``.

   In colder air the discharge temperature holds the compressor back: at
   −25/20 °C, 80 % of the nameplate at 4 kW, 72 % at 8 kW and 67 % at 15 kW, with
   ``capacity_binding == "discharge_temperature"``.

   With less air over a coil the unit delivers no more heat at ``rps_max``: the
   larger pressure ratio adds heat of compression, but the compressor moves less
   refrigerant, so the heating duty falls and the COP with it.

.. _ashp-wet-coil:

Coils in humid air
==================

A coil colder than the dew point of its air takes water out of that air, and
the refrigerant takes up the latent heat besides the sensible heat. The indoor
coil in cooling and the outdoor coil in heating follow the same relation.

.. chart:: xy-chart
   :data: coil-humid-air
   :name: ashp-coil-humid-air
   :alt: A psychrometric chart with the saturation curve and the line of the air through the coil. At 50 % room humidity the air enters at 27 °C with 11.2 g/kg of water, meets a coil at 13.8 °C and leaves at 15.2 °C with 10.0 g/kg; 3,224 W are sensible and 776 W latent. At 30 % the line is level: no water condenses.

   The air through the evaporating coil of the default unit at 4 kW: cooling a
   27 °C room at 35 °C outdoors, or heating a 20 °C room at 7 °C outdoors. It
   moves from its state towards saturated air at the coil's temperature and
   leaves part of the way there.

With entering air at :math:`T_{in}`, :math:`w_{in}`, the evaporating
temperature :math:`T_e`, the heat capacity rate of the air :math:`C` and the
effectiveness of the dry coil :math:`\varepsilon = 1 - e^{-UA/C}`, the sensible
and the latent heat are

.. math::

   Q_s &= C\,\varepsilon\,(T_{in} - T_e), \\
   Q_l &= C\,\varepsilon\,\frac{h_{fg}}{c_a}\,\max\bigl(0,\; w_{in} - w_{sat}(T_e)\bigr).

:math:`\varepsilon` is also the fraction of the line the air travels. Where the
coil is at or above the dew point, the second term is zero and the coil is the
dry one. For the same total heat, more humid air needs a smaller temperature
difference, so the evaporating temperature is higher.

The surface is taken to be at the evaporating temperature. A real fin is
warmer and takes out less water, so the latent heat is an upper bound for the
same ``UA``. ``UA`` and the default inputs are those of the dry coil.

.. dropdown:: The relation, its assumptions and their source

   The coil is the apparatus-dew-point / bypass-factor coil, the family
   EnergyPlus uses for DX cooling coils, written so that it reduces to the dry
   coil. It is also the classic wet-coil analysis, in which the difference
   between the enthalpy of the air and that of saturated air at the surface
   drives the heat (Threlkeld, 1970; Braun, Klein & Mitchell, 1989), with the
   resistance on the refrigerant side set to zero. The air leaves at
   :math:`T_{in} - \varepsilon\,(T_{in} - T_e)` and
   :math:`w_{in} - \varepsilon\,\max(0,\, w_{in} - w_{sat}(T_e))`. A wet coil is
   the dry coil with its driving temperature difference enlarged by
   :math:`(h_{fg}/c_a)\,\max(0,\, w_{in} - w_{sat}(T_e))`
   (:func:`tmhp.heat_exchanger.wet_coil_latent_difference`).

   - **The surface is at the refrigerant saturation temperature.** The
     resistance of refrigerant, tube and fin is not modelled. A catalogue cannot
     supply it: the published sensible heat ratio fixes the air side only, and in
     the COP the resistance cannot be told apart from the compressor's
     efficiency. Without it the evaporating temperature and the COP are slightly
     high by a nearly constant factor, which a compressor calibration to the
     same catalogue takes up. :func:`tmhp.calibrate_compressor` solves the rows
     of a water-heating catalogue by default; an air-to-air catalogue needs an
     adapter that solves its rows, passed as ``adapter``, and the library has
     none.
   - **The same UA wet and dry.** A wet surface changes neither the
     conductance nor the fin efficiency. The conductance of the indoor coil,
     ``hp_capacity / LMTD_iu_rated``, is by default a fixed ratio to the
     capacity (a rating-point LMTD of 6.5 K) and is not derived for a wet coil.
   - **Lewis number 1.** Heat and water vapour are transferred with the same
     effectiveness, which puts the leaving air on the straight line.
   - **Leaving air no wetter than saturated.** For air close to saturation, or a
     coil far below the dew point, the straight line passes above the saturation
     curve. The leaving air is then put on the curve at the same enthalpy, as
     EnergyPlus does (``CalcDoe2DXCoil``): the total heat and the airflow stay,
     and more of the heat is latent
     (:func:`tmhp.heat_exchanger.saturated_leaving_state`). The default unit at
     35/27 °C reaches the curve at its capacity ceiling from 80 % room humidity,
     and at the nameplate duty only above 95 %.
   - **The water leaves at the coil temperature.** :math:`h_{fg}` is the latent
     heat of water at :math:`T_e` (2,477 kJ/kg at 10 °C). Below the triple point
     (0.01 °C) the vapour deposits as frost with the heat of sublimation,
     2,834 kJ/kg (:func:`tmhp.heat_exchanger.surface_latent_heat`). The sensible
     cooling of the vapour that condenses is left out, about 1 % of the latent
     heat.
   - **Dry-air heat capacity and density** for :math:`C`
     (:ref:`ashp-air-density`). :math:`w_{in}` and :math:`w_{sat}` are CoolProp
     humid-air values at 101,325 Pa.
   - **No frost layer.** A coil below 0.01 °C takes water out as frost. The frost
     does not grow on the indoor coil, insulate it or block it. On the outdoor
     coil it is a correction of its own (:doc:`/concepts/shared/frost`).

   Braun, J. E., Klein, S. A., & Mitchell, J. W. (1989). Effectiveness models
   for cooling towers and cooling coils. *ASHRAE Transactions*, 95(2), 164-174.

   Threlkeld, J. L. (1970). *Thermal Environmental Engineering* (2nd ed.).
   Prentice-Hall.

Wet indoor coil (cooling)
-------------------------

Where the indoor coil is below the dew point of the room air, it condenses water,
and the heat it takes up is sensible and latent:

.. code-block:: python

   from tmhp import AirSourceHeatPump

   ashp = AirSourceHeatPump()
   row = ashp.analyze_steady(Q_r_iu=4000, T0=35.0, T_a_room=27.0, RH_room=0.5)

   row["Q_ref_iu [W]"]                # 4000: what the refrigerant takes up
   row["Q_iu_sensible [W]"]           # 3224
   row["Q_iu_latent [W]"]             # 776
   row["SHR_iu [-]"]                  # 0.81
   row["m_dot_iu_condensate [kg/s]"]  # 3.14e-4 (1.1 kg/h)
   row["Q_room_sensible [W]"]         # 3201: sensible, less the indoor fan's 23 W
   row["w_iu_a_out [kg/kg]"]          # 0.01004 (room air: 0.01120)
   row["RH_room_source"]              # "given"

``RH_room`` is the relative humidity of the room air, a fraction (0–1) at
``T_a_room``. :meth:`~tmhp.AirSourceHeatPump.max_capacity` takes it too, and
``analyze_dynamic`` takes ``RH_room_schedule`` with one entry for each step. Only
cooling steps read it; an entry that is not a number in 0–1 there stops the run
with a ``ValueError`` that names the step.

.. _ashp-default-room-humidity:

**The default is 47 %.** Without ``RH_room`` a cooling point is solved at the
relative humidity of the standard rating condition, 27 °C dry bulb and 19 °C wet
bulb (EN 14511-2:2022, Table 4), at any room temperature: 10.5 g/kg of water at
27 °C and 8.8 g/kg at 24 °C. It describes that condition and not your room, so
give the humidity where you know it. A row has the humidity it was solved at in
``RH_room [-]``, and ``RH_room_source`` says ``"given"`` or ``"default"``. The
value is ``tmhp.standard_conditions.RH_ROOM_COOLING_DEFAULT``. ``RH_room=0``, air
without water vapour, is the dry coil: all of its heat is sensible.

At the same 4 kW, more humid air is cooled with less electricity, because the
coil is warmer, and less of the 4 kW is sensible cooling: ``E_tot`` falls from
950 W with a dry coil to 756 W at 80 % room humidity, and the sensible part from
4,000 to 1,801 W.

.. dropdown:: The same 4 kW over the room humidity

   .. list-table:: Default 4 kW unit, 35 °C outdoor, 27 °C room, 4 kW coil heat
       :name: ashp-cooling-balance
       :class: fan-flow-cop
       :header-rows: 1
       :widths: 12 11 10 19 12 12 12 12

       * - Room humidity
         - Dew point [°C]
         - Tₑ [°C]
         - Sensible / latent [W]
         - ``SHR_iu``
         - Water [kg/h]
         - ``E_tot`` [W]
         - ``cop_sys``
       * - 0, 0.3
         - – / 8.0
         - 10.7
         - 4000 / 0
         - 1.00
         - 0
         - 950
         - 4.19
       * - 0.4
         - 12.3
         - 11.6
         - 3769 / 231
         - 0.94
         - 0.34
         - 927
         - 4.29
       * - 0.47 (default)
         - 14.7
         - 13.2
         - 3383 / 617
         - 0.85
         - 0.90
         - 890
         - 4.47
       * - 0.5
         - 15.7
         - 13.8
         - 3224 / 776
         - 0.81
         - 1.13
         - 875
         - 4.54
       * - 0.6
         - 18.6
         - 15.9
         - 2717 / 1283
         - 0.68
         - 1.88
         - 830
         - 4.79
       * - 0.7
         - 21.1
         - 17.8
         - 2244 / 1756
         - 0.56
         - 2.57
         - 791
         - 5.03
       * - 0.8
         - 23.3
         - 19.6
         - 1801 / 2199
         - 0.45
         - 3.23
         - 756
         - 5.26

By default (``request_basis="total"``) the request is the total heat of the coil.
For a room that needs a certain sensible cooling, pass that load with
``request_basis="sensible"`` (:ref:`ashp-sensible-request`). In a zone model use
``Q_room_sensible [W]`` for the heat balance of the air and
``m_dot_iu_condensate [kg/s]`` for its moisture balance.

What a row with a wet indoor coil does not contain:

- **Re-evaporation.** Water that evaporates off the coil while the compressor is
  off is not modelled.
- **Exergy of moist air.** ``X_a_iu_*`` are the thermal exergy of dry air. On a
  row whose coil removes water, ``Xc_iu_hx [W]``, ``X_eff_iu_hx [-]`` and
  ``X_eff_sys [-]`` are therefore NaN. ``RH_room=0`` gives them at every cooling
  point that runs.

:doc:`/validation/indoor-coil` compares the dry and the wet coil with catalogues.

.. dropdown:: Which requests condense water at the default humidity

   At the default room humidity, 35 °C outdoor and a 27 °C room, the default 4 kW
   unit runs from 1.08 kW up. It removes water at requests below 1.46 kW and above
   2.99 kW, and its coil stays dry between them. The upper bound is 88 % of the
   nameplate on a 2.5 kW unit and 54 % on a 15 kW unit. A large request needs a
   colder coil, and at the smallest ones the indoor fan is turned down, which makes
   the coil colder too. With a request below 1.08 kW the unit is off and removes no
   water.

.. dropdown:: When the electricity rises with the humidity

   The wet coil takes less electricity than the dry one on 179 of the 180 Daikin
   catalogue rows; on the other one the coil stays dry
   (:doc:`/validation/indoor-coil`). It is not so everywhere. Where the pressure
   ratio is on its floor a warmer evaporator lifts the condensing temperature with
   it, and the input can rise: a 2.5 kW unit delivering 2 kW at 15 °C outdoor and
   35 °C room draws 238.1 W dry (``RH_room=0``) and 255.8 W at 90 % room humidity.

.. dropdown:: Requests near the ends of the range with a wet coil

   The room humidity changes both ends of the range, because the coil carries more
   at a given evaporating temperature.

   **The largest heat.** ``max_capacity(..., RH_room=...)`` is the ceiling of the
   wet coil. A request equal to it is delivered with ``Q_unmet [W] == 0``. The
   row can be labelled in two ways. Where the search of the request itself
   delivers the duty, the row is an ordinary one (``capacity_clamped`` is
   ``None``). Where it does not, the row is the ceiling's own state, re-solved,
   with ``capacity_clamped == "max"`` and ``capacity_binding`` naming the limit
   (default 10 kW unit at 46 °C outdoor and a 27 °C room at 32 %: 14,124 W
   with ``capacity_binding == "condensing_temperature"``). A request under the
   ceiling by no more than 0.1 %, the width to which the ceiling itself is
   searched, can get this second answer and then delivers up to 0.1 % more than
   was asked.

   **The smallest heat.** At a low outdoor temperature the cycle sits on its
   lowest pressure ratio (1.5), and each coil has to carry its duty at no less
   than its fan's smallest airflow. A wet indoor coil then carries more than a
   small duty, and no pair of approaches runs. Such a request is off with
   ``failure_reason == "hx_not_converged"``: about 1.61 kW is the least for the
   default unit at 10 °C outdoor and a 27 °C room at 90 %. At the default 47 % and
   with the dry coil the unit runs down to 1.28 and 1.07 kW there, and a smaller
   request is off for the compressor's lowest speed (``"compressor_min_speed"``).
   At 5 °C outdoor the reason is ``"hx_not_converged"`` at the default humidity
   too, below 1.38 kW. Fans with a high smallest airflow raise that duty: with both
   at 65 % of the largest, nothing below about 8.2 kW runs at 15 °C outdoor and a
   saturated 35 °C room.

   Room air that holds any water vapour gets this treatment, also where none
   condenses. Asked for 1,130 W at 0 °C outdoor and a 27 °C room, the default unit
   is off with ``"cycle_invalid"`` at ``RH_room=0`` and, with ``RH_room=0.02``, off
   for the coil (0 W, ``"hx_not_converged"``), while 1,140 W runs.

   **A fan held at one airflow** (a constant-speed fan,
   :doc:`/concepts/shared/fans`) leaves its coil one approach temperature for
   each duty. With a wet indoor coil on the lowest pressure ratio, this leaves a
   narrow range of duties or none: with both fans held at their largest airflow,
   the 4 kW unit at 8 °C outdoor and a saturated 35 °C room runs between 13.90
   and 13.92 kW only.

   - **A narrow range can be missed.** The searches sample the duty, so
     ``max_capacity`` can report ``Q_max [W] == 0`` with
     ``binding == "infeasible"``, and ``analyze_steady`` an off row with
     ``"hx_not_converged"``, although a duty in between would run.
   - **A request under the ceiling can fall short.** The row then has
     ``capacity_clamped == "max"`` and an unmet duty although ``max_capacity``
     reports more. A 4 kW unit with its outdoor fan held at the largest flow,
     at 43 °C outdoor and a saturated 27 °C room, has a ceiling of 8,107 W and
     runs a request 0.2 % under it at 6,559 W.

   Leave the fan a range of airflows to avoid both. The default smallest airflow
   is 15 % of the largest.

.. _ashp-wet-outdoor-coil:

Wet outdoor coil (heating)
--------------------------

In heating the outdoor coil is the evaporator, and at most outdoor states it is
below the dew point or the frost point of the air. It is wet by default. The
latent heat it takes from the outdoor air raises the evaporating temperature,
the COP and the largest heat. At 4 kW between −7 and 7 °C outdoors, the wet coil
evaporates 1.6 to 3.0 K warmer than a dry one, and the COP is 6 to 14 % higher.
``outdoor_wet_coil=False`` solves the coil dry.

.. dropdown:: Dry and wet outdoor coil at 7, 2 and −7 °C

   The default 4 kW unit heating a 20 °C room at 4 kW, 84 % outdoor humidity,
   frost and defrost included:

   .. list-table::
       :class: fan-flow-cop stack-term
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
         - −1.54
         - 0.53
         - −7.29
         - −4.26
         - −15.18
         - −13.56
       * - ``Q_ou_latent [W]``
         - 0
         - 1,108
         - 0
         - 963
         - 0
         - 572
       * - Water taken out [kg/h]
         - 0
         - 1.60
         - 0
         - 1.22
         - 0
         - 0.73
       * - ``cop_sys [-]``
         - 4.71
         - 5.03
         - 3.07
         - 3.50
         - 2.72
         - 2.88
       * - Ceiling, ``max_capacity`` [kW]
         - 7.47
         - 7.47
         - 5.34
         - 5.91
         - 4.80
         - 5.05

What a call sets and what the row then reports:

- **Humidity.** ``RH_out`` of the call or ``RH_out_schedule`` of the run. Without
  one the model uses that of its :class:`tmhp.DefrostModel`, 84 % by default.
- **Results.** ``Q_ref_ou [W]`` is the sum of ``Q_ou_sensible [W]`` and
  ``Q_ou_latent [W]``. The water is ``m_dot_ou_condensate [kg/s]``.
- **Frost.** The coil relation takes the frost out of the air and stops there.
  The frost layer and the defrost are a correction of their own
  (:doc:`/concepts/shared/frost`): the row is the mean over frosting and defrost.
- **Exergy.** ``Xc_ou_hx [W]`` includes the latent heat but not the moisture of
  the air, so on a wet row it overstates the coil's destruction.

Fans and air
============

The airflow is a result, not an input. :doc:`/concepts/shared/fans` lists the
inputs of the fans, their power curve and what a constant-speed fan does.

.. _ashp-fan-control:

Fan flows: the point of least power
-----------------------------------

.. chart:: xy-chart
   :data: fan-flow-power
   :name: ashp-fan-flow-power
   :alt: Electricity over the airflow of one fan. Cooling at 2 kW, the total falls from 527 W at 30 % of the largest outdoor airflow to 440 W at 73 %, which the model chooses, and rises to 458 W at 100 %. At 4 kW it falls up to the largest airflow. For the indoor fan it falls up to 98 % of the largest airflow at 2 kW and up to the largest airflow at 4 kW.

   The default 4 kW unit cooling a 27 °C room at 35 °C outdoors, with one fan
   held at the airflow on the axis and the other left to the model. The filled
   area is the electricity of both fans. The curve starts at the smallest
   airflow that carries the duty.

More air lets a coil carry its heat with a smaller temperature difference,
which saves compressor electricity, and costs fan electricity. The model runs
each fan where the total is least. The search stops within 0.1 W of that input.

- **The indoor fan** runs at or close to its largest airflow from nameplate to
  half load, because it draws little against what it saves.
- **The outdoor fan** slows with the load (0.61 to 0.45 m³/s from nameplate to
  half load in cooling).
- **The coil that evaporates**, outdoor in heating and indoor in cooling, runs at
  least 5.5 K from its air by default, because the suction superheat needs it
  (:ref:`fixed-superheat`). A lightly loaded coil could carry its duty at less. The
  unit runs it at 5.5 K with less air instead, and at the fan's smallest airflow with
  area to spare.

A real unit runs its indoor fan at the step its user selects and its outdoor
fan on a controller's map. The result is therefore close to the best the fans
can do, not a prediction of a controller:

.. list-table:: System COP by fan flow
   :name: ashp-fan-cop
   :class: fan-flow-cop stack-term
   :header-rows: 1
   :widths: 40 15 15 15 15

   * - Fan flows
     - Cooling 2 kW
     - Heating 2 kW
     - Cooling 4 kW
     - Heating 4 kW
   * - Least power (the model)
     - 4.50
     - 5.48
     - 4.47
     - 5.03
   * - Indoor fan held at 70 % of its largest flow
     - 4.40
     - 5.20
     - 4.26
     - 4.41
   * - Indoor fan held at 50 %
     - 4.27
     - 4.71
     - 3.87
     - 3.72
   * - Both fans held at their largest flow
     - 4.32
     - 4.77
     - 4.47
     - 4.94

The unit is the default 4 kW one, cooling a 27 °C room at the default humidity and
35 °C outdoors and heating a 20 °C room at 7 °C outdoors. With the indoor flow at
half, the COP is 5 % and 14 % lower at half load and 13 % and 26 % lower at
nameplate load. In cooling the colder coil also takes more water out of the air,
and the latent heat makes up part of the lost flow. At half the flow the unit no
longer carries its nameplate in heating: its coil gives 3.95 kW (refrigerant
side), and the figure in that row is at that duty.

Catalogues are measured at a declared indoor airflow, so a comparison with them
sets that airflow as the largest one. A seasonal figure needs the fan held at the
setting that is used.

.. dropdown:: Holding a fan at one setting

   Equal limits hold a fan:

   .. code-block:: python

      from tmhp import AirSourceHeatPump

      largest = AirSourceHeatPump().dV_iu_fan_a_max
      half = 0.5 * largest
      low_fan = AirSourceHeatPump(dV_iu_fan_a_min=half, dV_iu_fan_a_max=half)

   The flow limits belong to the machine, not to a call. A building simulation that
   knows the room airflow of each hour needs one model for each airflow.

   The search runs the indoor fan at its largest flow, 0.232 m³/s, in three of
   the four cases of the table. In cooling at 2 kW it stops at 0.227 m³/s, where
   the total input is within 0.1 W of the input at the largest flow. Holding
   both fans at full flow costs 4 % and 13 % at half load, where the outdoor fan
   draws more than the compressor saves, and at most 1.9 % at nameplate load.

   Where no point carries the duty, the search ranks by the shortfall instead, or,
   at the minimum speed, by the heat delivered beyond the duty. A duty met at the
   minimum speed is met along a line of approach pairs. The search solves for the
   least input along that line, to 0.02 K of the condenser approach, which leaves
   less than 0.03 % of the input.

.. dropdown:: Fan power from a catalogue

   Each fan's rated power is stated at its rated flow, which is
   also its largest flow unless ``dV_*_fan_a_max`` is given. The default fan
   curve draws 0.998 of the rated power at the rated flow and less below it.
   The rated power is the rated flow times ``dP_*_fan_rated`` over
   ``eta_*_fan_rated`` (60 Pa and 0.6 when not given), or, where a catalogue
   gives the fan's power in watts, ``E_iu_fan_rated`` / ``E_ou_fan_rated`` as
   given. A power together with a pressure or an efficiency for the same fan is
   refused, because the two would give two rated powers. A motor rating ("Fan
   Motor (W)") is the most the motor draws, so as a rated power it is an upper
   bound.

   .. code-block:: python

      from tmhp import AirSourceHeatPump

      # LG KSSJB481A indoor unit, 1,765 CFM and a 400 W fan motor
      unit = AirSourceHeatPump(dV_iu_fan_a_rated=0.833, E_iu_fan_rated=400.0)

.. _ashp-indoor-airflow:

Indoor airflow
--------------

The rated indoor airflow defaults to the largest airflow that wall-mounted units
of that capacity publish: ``0.0320 × kW + 0.1035`` m³/s for a cooling-rated
unit, 0.232 m³/s at 4 kW (:func:`tmhp.default_inputs.estimate_max_airflow`;
:doc:`/validation/defaults`, *Maximum fan airflow*).
``indoor_unit_type="floor_standing"`` selects that class instead. A cassette or
a ducted unit has no catalogue class and needs ``dV_iu_fan_a_rated``. The rated
airflow is also the fan's largest airflow unless ``dV_iu_fan_a_max`` is given.

The airflow decides the supply-air temperature and most of the temperature lift.
At nameplate capacity the default unit supplies air at 34 °C in heating a 20 °C
room and at 15 °C in cooling a 27 °C room at the default humidity, with the
refrigerant saturated 16 K and 14 K from the room air. In cooling the air changes
temperature less, because part of the duty is latent heat. The indoor fan draws
about 0.6 % of the nameplate capacity at rated flow, both fans together 1.3 to
2.1 %.

At part load the supply air comes closer to the room temperature, because the
airflow stays large. Only well below half load does the model turn the indoor
fan down: at 7 °C outdoor and a 20 °C room, to 89 % of its largest airflow at
1.5 kW. Describe a unit that slows its fan for comfort with ``dV_iu_fan_a_max``.

.. _ashp-air-density:

Air density
-----------

A fan moves a volume of air, and a coil exchanges heat with a mass of it. Both
coils take the density of the air they draw in, as dry air at one standard
atmosphere (:func:`tmhp.air_properties.air_density`): 1.422 kg/m³ at −25 °C,
1.225 at 15 °C and 1.145 at 35 °C. A given airflow therefore carries 16 % more
heat capacity at −25 °C than at 15 °C, and 6.5 % less at 35 °C.

``dV_ou_a``, ``dV_iu_a`` and the rated flows and limits of the fans are actual
volume flows at the coil inlet. Catalogues often quote standard air
(1.204 kg/m³). At 20 °C the two are the same; the actual flow is 2.4 % larger at
27 °C and 5 % larger at 35 °C. Pass the actual flow when the difference matters.

Altitude is left out (18 % less density at 1,600 m), and so is the humidity of
the air (0.2 to 0.4 % more heat capacity per cubic metre at room and summer
conditions).

.. dropdown:: What the density of the inlet air is worth

   For the default unit against the same model with standard air of 15 °C
   (1.225 kg/m³) on both coils:

   - **Heating.** The outdoor coil gains air mass in the cold (at −7 to −15 °C the
     evaporating temperature is 0.2 K higher at nameplate capacity; at half load it is
     the lowest one the superheat needs, with either air) and the indoor coil loses
     1.7 % at a 20 °C room (the condensing temperature is 0.2 K higher). The two nearly
     cancel: from 7 to −15 °C the COP at nameplate capacity is between 0.3 % lower and
     0.4 % higher, and at half load between 0.2 % lower and 0.05 % higher.
   - **Cooling.** Both coils move warm, lighter air. At 35 °C outdoors and a
     27 °C room the evaporating temperature at nameplate capacity is 0.2 K lower
     and the COP 1.4 % lower (1.1 % at half load). At a 30 °C room and 45 °C
     outdoors the COP at nameplate capacity is 1.9 % lower.
   - **Ceiling.** The largest duty the indoor coil carries inside the approach
     bounds falls with the room-air density, by 1.2 % at a 20 °C room. It is the
     heating ceiling of the default unit in mild weather: at 7 °C / 20 °C, 187 %
     of its nameplate.

   On each coil the air takes up the sensible heat ``Q_s`` of the refrigerant and
   the power ``E_fan`` of the fan:

   .. code-block:: text

      c_a * rho(T_in) * dV * (T_out - T_in)
          = Q_s + E_fan

   On a row averaged over frost this holds on the indoor side. On the outdoor side
   it holds for the coil alone, from ``T_ou_a_in`` to ``T_ou_a_mid``, because the
   power of the fan and the heat of the coil are averaged differently
   (:doc:`/concepts/shared/frost`).

   The conductance of a coil follows the volume flow of its fan
   (``UA_rated * (dV / dV_ref) ** n``), and the fan power follows its curve in
   the volume flow. The fan laws make the power at a fixed volume flow
   proportional to the air density, which is not applied. Applied, it would add
   16 % to the outdoor fan's power at −25 °C and take 6 % off it at 35 °C, which
   is about 0.4 % of the total input in both cases.

.. _ashp-sensible-request:

A request on the room's sensible load
=====================================

A building simulation hands over the sensible load of a zone: the heat its air
has to lose or gain. By default ``Q_r_iu`` asks for the heat of the coil, which
differs from that load by the heat of the indoor fan and, with a wet coil, by
the latent heat. ``request_basis="sensible"`` asks for the load of the room.

.. chart:: range-chart
   :data: ashp-two-requests
   :name: ashp-two-requests
   :alt: Two requests of 4,000 W in cooling. As coil heat the coil takes 3,224 W sensible and 776 W latent, and 3,201 W reach the room air. As sensible heat of the room the coil takes 4,023 W sensible and 1,949 W latent, and the room air loses 4,000 W.

   The same 4 kW asked for on each basis, cooling a 27 °C room at 50 % humidity
   and 35 °C outdoors: the heat the coil takes up and the heat the room air loses.
   The dashed line is the request, the figure on the right the electricity.

Use ``"sensible"`` for a load from a zone heat balance, with the zone's
temperature as ``T_a_room`` and its humidity as ``RH_room``. Keep ``"total"``
where the number is the heat of the coil: a rating point, the capacity in a
catalogue, or a coil load that an air-loop model has worked out.

The row is the one ``"total"`` gives for the coil duty that was found. Only
``Q_request [W]`` and ``Q_unmet [W]`` are on the requested basis;
``Q_ref_iu [W]``, ``Q_max [W]`` and ``Q_min [W]`` stay heat of the coil. The
latent heat comes with the sensible cooling and is not part of the request.

Beyond the range of the unit the rules of :ref:`part load <ashp-part-load>`
hold, with the unmet load on the basis of the room:

- **Above the largest heat** the unit runs at its largest coil duty, and
  ``Q_unmet [W]`` is what the room is short of. Asked for 5.5 kW of sensible
  cooling in the room above, the unit delivers 4,916 W with 584 W unmet, at a
  coil heat of 7,984 W. ``max_capacity`` gives this sensible heat as
  ``Q_room_sensible_at_Q_max [W]``. It belongs to the largest coil duty. With a
  wet coil a slightly smaller one can take a few percent more out of the room: at
  the largest duty the condensate may already freeze, and freezing raises the
  latent share.
- **Below the smallest** the unit is off and the whole request is unmet (300 W at
  30/26 °C on the default unit). The indoor fan is off with the compressor. For a
  zone whose fan runs all the time, add the heat of that fan to the load.
- **A fan held at one airflow** can leave a request under the largest heat short.
  Do not size such a unit by ``Q_room_sensible_at_Q_max [W]``.

.. dropdown:: The two requests in code, and a run

   .. code-block:: python

      from tmhp import AirSourceHeatPump

      ashp = AirSourceHeatPump()
      zone = dict(T0=35.0, T_a_room=27.0, RH_room=0.5)

      coil = ashp.analyze_steady(Q_r_iu=4000, **zone)   # request_basis="total", the default
      room = ashp.analyze_steady(Q_r_iu=4000, **zone, request_basis="sensible")

      coil["Q_room_sensible [W]"]   # 3201
      room["Q_room_sensible [W]"]   # 4000
      room["Q_ref_iu [W]"]          # about 5.97 kW of coil heat
      room["Q_iu_latent [W]"]       # 1949
      room["E_tot [W]"]             # 1552 (875 W for a coil heat of 4000 W)
      room["Q_request [W]"]         # 4000, on the basis the row names:
      room["request_basis"]         # "sensible"

   ``analyze_dynamic`` takes the same argument for a whole run. The example is a
   cooling hour and a heating hour. For a year of hourly loads, use the time
   checks in :ref:`annual-electricity` and pass the zone humidity and the
   sensible load of each hour.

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

.. dropdown:: How the coil duty is found, and how close

   Every trial is a solve on the total basis at another coil duty, and
   ``request_solves [-]`` counts them: three for a dry coil or in heating, a few
   more for a wet coil and twelve at the most. In cooling the coil carries more
   than the request (4,023 W for 4 kW with a dry coil at 35/27 °C). In heating it
   carries less, because the fan's heat is part of what the room receives
   (3,977 W for 4 kW at 7/20 °C). In heating with frost the row is the mean over
   frosting and defrost, and that mean equals the request (the default 4 kW unit
   asked for 3 kW of sensible heating in a 20 °C room at 0 °C outdoor and 85 %
   outdoor humidity: a coil heat of 2,981 W and an electrical input of 783 W,
   both means).

   ``Q_room_sensible [W]`` matches the request to 1e-6 of it on a dry coil whose
   fans modulate, and to 1e-4 otherwise: the operating point of a wet coil is
   located to 0.1 W of input, and its sensible share scatters by about that much.
   A row inside the tolerance has ``Q_unmet [W]`` zero.

.. dropdown:: Requests that no coil duty meets

   The sensible heat does not rise with the coil duty everywhere.

   - **Where condensation sets in**, the next larger duty can take less sensible
     heat. A 2.5 kW unit at 35 °C outdoor and a 27 °C room at 60 % takes 1,100 W
     at a coil heat of 1,110 W and 1,035 W at 1,120 W. A request in such a stretch
     is met at one of the duties that have it.
   - **With the outdoor fan held at one airflow**, the operating point can pass
     from one indoor airflow to another between two neighbouring duties. A 4 kW
     unit at 30 °C outdoor and a 35 °C room at 50 % takes 2,249 W at a coil heat
     of 3,953 W and 3,139 W at 3,954 W. A request between the two gets the lower
     row and the difference as ``Q_unmet [W]``.
   - **With a wet coil** the sensible heat can step by slightly more than the
     tolerance from one duty to the next. A request inside the step gets the
     lower row, with ``request_solves [-]`` at twelve and an unmet load of a
     fraction of a watt.

   A trial whose coil duty has no operating point ends the search with that off
   row, except where the duty is too small for a wet coil: the search then goes
   on to larger duties.
