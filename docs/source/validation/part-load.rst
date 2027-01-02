.. index:: ! part load, ! minimum load

===================
Part-load behaviour
===================

At fixed temperatures the COP of a variable-speed unit rises as the load falls
from the maximum, changes little over the middle of the range and falls again as
the compressor slows down further. At the smallest load the unit can run at it is
well under its highest value. Below that load the unit is off. The modelled COP at
small loads is low against certified units
(:ref:`panel-b-the-certification-trajectory`).

.. chart:: xy-chart
    :data: part-load
    :name: part-load-chart
    :alt: COP of the 9 kW ASHPB (air-to-water) against its load, one curve for each outdoor temperature from −15 to 12 °C. With water leaving at 45 °C and 7 °C outside, COP is 3.48 at the maximum heat, 4.01 at 47 % of it and 2.92 at the smallest load, 13 % of the maximum.

    A 9 kW R32 ASHPB in steady operation with frost and defrost, at a constant
    water flow. The right end of a curve is the most heat the unit delivers: at
    the top speed of the compressor (120 rev/s), or in cold air with hot water at
    the limit of the discharge temperature. The open point is its speed floor
    (15 rev/s). A curve without an open point ends at small loads where the
    discharge gas comes to its limit. A grey point marks 9 kW. Dashed stretches
    lie outside the data of the compressor maps (:doc:`compressor-maps`).


.. _two-different-curves:
.. _panel-a-fixed-temperatures:

What the curves show
====================

- **The highest COP is not at full load.** With water leaving at 45 °C and
  7 °C outside, COP is 3.48 at the maximum heat and 4.01 at 47 % of it. At a
  smaller load the heat exchangers are large for the heat they pass, so the
  evaporating and condensing temperatures move closer together. In colder air
  the peak lies at a higher load: 52 % of the maximum at −7 °C and 64 % at
  −15 °C.
- **Around the peak the curve is flat.** In the same case COP stays within 5 %
  of its peak from 30 to 76 % of the maximum. The water temperature matters
  more: the peak is 5.07 with water at 35 °C and 3.24 at 55 °C.
- **At small loads the COP falls.** The compressor becomes less efficient as it
  slows down. At the smallest load COP is 16 to 30 % under the peak of its curve.
  On a curve that ends at the speed floor most of that fall lies below 30 rev/s,
  where the compressor maps have no data
  (:ref:`limits of the maps <compressor-maps-low-speed>`).
- **The unit stops at its speed floor.** The smallest load is 12 to 14 % of the
  maximum. The compressor is at its lowest speed there and the outdoor fan at or near
  its smallest airflow, which costs up to 5 % of the COP over the last few percent of
  the load. The unit is off for any smaller request.
- **Hot water in cold air narrows the range.** At −15 °C with water at 45 °C, and
  at −7 °C with water at 55 °C, the limit of the discharge gas ends the curve on
  both sides. The maximum is reached at 113 and 105 rev/s, before the top speed.
  At small loads the slow compressor is less efficient and heats its gas more: the
  curves end at 17 and 24 % of the maximum, at 21 and 25 rev/s, above the speed
  floor. At −15 °C with water at 55 °C the gas is above its limit at every load,
  so the unit does not run and has no curve.

The rated capacity, or nameplate, is not the top of the range. At the three
conditions 7 °C air with 35 °C water, 7/45 °C and −7/45 °C, 9 kW is 47 %, 47 %
and 81 % of the maximum heat. "Full load" therefore means different things in
different sources: the switch *Load as a share of* draws the same curves over
the rated 9 kW.

.. dropdown:: Get the maximum capacity of a unit

    A request above what the machine can deliver is answered at the top speed
    rather than refused. ``AirSourceHeatPumpBoiler.analyze_steady`` then returns
    the heat of the top speed with ``capacity_clamped == "max"`` and
    ``capacity_binding == "compressor"``, that heat as ``Q_max [W]``, and the
    request as ``Q_request [W]``; a larger request gives the same point. Below
    the ceiling ``Q_max [W]`` is NaN, so the maximum at a condition is read from
    a deliberately large request (the figure uses three times the nameplate,
    ``scripts.validation.part_load_figure.maximum_capacity``). When another
    limit binds before the compressor's top speed, ``capacity_binding`` names it
    (``discharge_temperature`` or ``condensing_temperature``, for example). The
    heat at such a limit is found to within 1 % of the *request*, so ask once more
    for 2 % above the answer to come closer to it, as the figure does. At −7/55 °C
    the discharge temperature reaches ``T_dis_max`` (150 °C for R32) at 105 rev/s,
    before the top speed, and the maximum is 9.9 kW. For ASHP
    (``AirSourceHeatPump``), read the same ceiling from a method:
    ``max_capacity(T0, T_a_room, mode=...)["Q_max [W]"]``.

.. dropdown:: Why the curves have this shape

    **Heat exchangers against the compressor.** Two effects set the shape
    without frost. The heat exchangers grow large relative to the duty, which
    raises COP, in the evaporator until it reaches its smallest approach. The
    compressor works against that at low speed: at +7/45 °C its overall
    efficiency (``eta_ov``) is 0.69 at the maximum, 0.73 at 70 % of it, 0.71 at
    the peak, 0.64 at 30 % and 0.48 at the smallest load. Their balance is
    measured by ``validation/fixed_boundary_plr/decompose`` on the running cycle:
    with the default maps the same model gains 1.3 % between full load and 80 %
    load, and loses 15.9 % between full load and the speed floor (R32, 7 °C air,
    water entering at 42.5 °C); ASHP, at pressure ratios of 2.3 to 2.7 at full
    load, changes by −41 to −4 %. (These ends are the smallest loads of the study
    that run.) None of these shapes is prescribed. At small loads the compressor
    maps take back more than the heat exchangers give.

    **The smallest approach of the outdoor coil.** As the load falls, the outdoor
    coil comes down to the smallest approach its superheat admits, 5.5 K
    (:ref:`fixed-superheat`). With 35 and 45 °C water at 7 °C and 45 °C water at
    −7 °C it holds this approach from 30 %, 34 % and 62 % of the maximum down. Above
    that load a smaller duty is carried at a higher evaporating temperature. Below
    it the evaporating temperature stays where it is, and the compressor loses
    efficiency with its speed. At 7 °C outside the peak lies above that load: the
    compressor loses more there than the warmer evaporator gives. At −7 °C it lies
    below.

    **Both ends are extrapolated.** The measured R290 scroll behind the maps
    runs from 30 to 110 rev/s, and with 35 or 45 °C water at 7 °C and 45 °C water
    at −7 °C the flag ``efficiency_extrapolated`` is clear from 28–30 % to 92 %
    of the maximum. The maximum and the last part of the curve above the speed
    floor are the maps followed past their data. Most of the fall at small loads
    lies there: at +7/45 °C COP is 3.79 at the smallest load inside the data, 6 %
    under the peak, and 2.92 at the end of the curve, 27 % under it.

    **The wet outdoor coil.** The colder the outdoor coil, the more water it
    condenses from the outdoor air (:ref:`ashpb-wet-outdoor-coil`; relative humidity
    0.84 by default), so it adds most at the top speed, and it carries a load at a
    smaller approach than a dry coil does. With a dry coil (``outdoor_wet_coil=False``)
    the +7/45 °C curve comes to the smallest approach at 24 % of its maximum instead of
    34 %, and rises at every step from COP 3.18 at the maximum to a peak of 3.81 at
    46 % of it (46 rev/s), close to the 47 % of the wet coil. The wet coil adds 9.5 %
    at the top speed and 5.3 % at the peak.

    **Frost.** The curve at −7 °C air and 45 °C water carries the frost and
    defrost adjustment, which is on by default (:ref:`ashpb-frost`) and follows
    the evaporating temperature of the outdoor coil
    (:ref:`frost at part load <ashp-frost-load>`): it costs more at a higher
    load and eases as the load falls, until the coil reaches its smallest approach, and
    that easing is most of what makes the curve rise below the nameplate duty. Without
    it (``defrost=False``) the same curve reads COP 2.96 at the nameplate duty (77
    rev/s), 3.00 at 75 % of it and 2.15 at the speed floor (19 % of the nameplate):
    within 2 % of its nameplate-duty value down to 54 % of the nameplate, and 28 % under
    it at the end of the curve. With the adjustment the curve
    rises 5.6 % from the nameplate duty to 75 % of it, against 1.4 % without,
    and ends at the floor 25.3 % under its nameplate-duty value, against 27.5 %
    under it without. The low-load end is where the compressor maps are
    extrapolated: at the floor the frosted point runs at 15 rev/s and a pressure
    ratio of 5.3, with an overall efficiency (``eta_ov``) of 0.447 against 0.675
    at the nameplate duty, and a larger share of its electrical input leaves the
    shell as heat (``f_loss``): 0.259 against 0.111. The maps' data start at 30
    rev/s, and below that speed the maps are followed as they are
    (``efficiency_extrapolated``; :doc:`compressor-maps`).

    **Constant entering water.** With the *leaving* water held, the temperature
    the refrigerant has to exceed does not move with the load. With the *entering*
    water held (the last option of the chart, 30 °C), the temperature rise across
    the condenser shrinks with the load and the curve rises further: at 7 °C air
    it peaks at COP 5.17 (6.87 kW, 38 rev/s), 2.3 % above its value at 9 kW, and
    ends at 4.04. The 9 kW point is the same in both cases, 7 °C air and water
    from 30 to 35 °C.

.. dropdown:: Below the speed floor the model does not run, and says so

    Once the compressor can go no slower the model cannot follow a smaller
    request. Each operating point the search tries is closed on the heat it
    actually delivers at that speed rather than on the heat that was asked
    for, so a request below the least of those deliveries has no operating
    point. (Closing the tank-side condenser on the request instead would make
    the condensing temperature follow a request the machine cannot meet, and
    the reported COP would rise as the request fell.)

    The search compares candidates on electrical input per unit of heat
    delivered (:mod:`tmhp._opt_utils`). A candidate that falls more than 2 %
    short of the request is given a penalty in place of that figure, scaled by
    one plus its fractional shortfall; the ASHP unit scores a candidate already
    at its top compressor speed on its shortfall in watts instead. A run on the
    speed floor delivers at most about 0.01 % more than the request. There is no
    minimum output set beforehand, and a request runs wherever an operating
    point delivers it -- at the bottom of the range that is a point with the
    outdoor fan turned down towards its smallest airflow (15 % of rated by
    default). A request no operating point delivers is the unit off,
    ``capacity_clamped == "min"``, with the least the floor was found to deliver
    in ``Q_min [W]``: the *requested* part-load ratio and that capacity ratio
    are two different numbers, and the output carries both.

    At air 7 °C, water entering at 42.5 °C and 9 kW R32 the outdoor fan stays
    above 25 % of rated flow over the whole sweep and the air-side temperature
    drop stays within 4.52 K. In the ASHP sweep the fan stays above 23 %, and the
    outdoor air cools by at most 4.2 K in heating and warms by at most 6.5 K in
    cooling, but for the last point in cooling: there the compressor is at its
    lowest speed, the fan at 18 % of rated flow, and the air warms by 11.0 K.
    Below the smallest duty that runs the model
    does not run (``failure_reason == "compressor_min_speed"``,
    :mod:`tmhp.min_capacity`): each curve ends at the machine solved
    at the least the floor delivers, and the requests below it have no point.
    Where the discharge gas of the slow compressor is above its limit first, the
    reason is ``discharge_temp_above_max``, and the curve ends at the smallest
    load whose gas is within the limit.

    At −7 °C air and 45 °C water the floor machine has a COP of 1.84 and
    delivers 1.40 kW (16 % of the nameplate); the requests below it are off.
    The outdoor-approach search finds the narrow band of approaches the fan can
    serve from the coil's capacity margins at the fan flow limits.

.. dropdown:: Compare with other part-load curves: what the load is divided by

    EN 14825 divides by the *design heating demand*, a quantity that does not
    depend on temperature; Kinab and Dongellini divide by the full-load capacity
    at the same temperature, which does: with water leaving at 35 °C, the
    machine of the first chart has 1.9 times the capacity at 12 °C that it has
    at −7 °C. Plotting both on one axis produces a figure that means nothing.
    The first chart of this page divides by the maximum capacity at the same
    temperatures or by the rated capacity; the chart below uses the points of
    EN 14825.


.. _panel-b-the-certification-trajectory:

Against certified units
=======================

EN 14825 rates a unit at four points, A to D, and lowers the flow temperature
with the load: 34, 30, 27 and 24 °C for underfloor heating. The load and the
temperature lift fall together, so COP climbs all the way to the lightest point.
**97.3 %** of the certified units declare a higher COP at D than at C.

.. chart:: xy-chart
    :data: part-load-certified
    :name: part-load-certified-chart
    :alt: Upper plot, COP at the four points of EN 14825. The model rises from 3.26 at A to 6.38 at D. It is inside the middle 80 % of the certified units at A and below it at B, C and D. Lower plot, the heat the unit delivers against the heat the point asks for. At D it delivers 3.44 kW where 0.90 kW is required.

    The 9 kW R32 ASHPB sized for a design load of 6 kW, against 9,062 certified
    units. The grey area spans the 10th to the 90th percentile. Average climate,
    low-temperature application.

The modelled trajectory rises monotonically A → D. It sits inside the certified band
at A, between the 75th and the 90th percentile, and below it at B, C and D, by 0.19, 0.39
and 0.02. At all four points the outdoor coil runs at the smallest approach its superheat
admits, 5.5 K (:ref:`fixed-superheat`). The certified data were not used to fit the
compressor maps or to choose their form.

.. admonition:: The part-load result became worse with the present compressor maps
    :class: warning

    With the maps before these (``ossorio-r290-2026-11-30``) this trajectory was
    inside the band at A, C and D. Over the 30 cases of the EN 14825 study 45 of the
    120 points are inside the band, against 90 with the maps before. The rise of COP
    from A to D is inside the certified range in 16 cases, against all 30.

    The compressor turns at 25 rev/s at B and at 16 rev/s at C and D. Below 30 rev/s
    there are no measurements, and the maps are followed as they are. Their overall
    efficiency falls faster there than that of the maps before
    (:ref:`limits of the maps <compressor-maps-low-speed>`). Where part load decides the result, calibrate
    on part-load points of the machine, or compare with its certificate.

At C and D the unit cannot modulate down to the load of the test point and
delivers more, 3.44 kW where 0.90 kW is required at D. Certified units do the
same: 55 % of the certified records, over the low- and the medium-temperature
application, declare a *higher* heat output at D than at C, which is the sign of
a unit at its speed floor.

.. dropdown:: The certified records and their source

    Heat Pump Keymark is European third-party certification: an accredited
    laboratory measures to the standard and the declared values are published.
    The chart reads the 9,062 records of the low-temperature application, one for
    each unit, and the COP of 96.9 % of them rises at every single step from A to
    D. With the medium-temperature application the source holds 18,106 records of
    9,162 models from 169 manufacturers. 94 % of the records are of units that
    take their heat from air, and the others take it from brine or water. "W35"
    and "W55" name an *application* and not a fixed flow temperature.

    The percentiles are ``validation/data/keymark_en14825_summary.csv``.
    Rebuilding them with
    ``uv run python -m validation.extraction.keymark_declared`` needs the
    certificate records themselves: copy the ``input/csv`` directory of
    `hplib <https://github.com/FZJ-IEK3-VSA/hplib>`_ to
    ``validation/evidence/data/hplib/csv/``. That directory is not in the
    repository; without it the command stops with an error that says so.

.. dropdown:: Other capacities and refrigerants: the 30 cases of the study

    The EN 14825 study behind :doc:`compressor-maps` runs this trajectory for 30
    cases (capacity, refrigerant, sizing ratio, two applications). Its shape
    check counts the number of cases whose COP(D)/COP(A) lies inside the
    certified population's p10–p90. On the study's 30 cases the defaults pass
    that shape check in 16 and the level check (every point inside its p10–p90)
    in none. The 14 cases that fail the shape check are of the low-temperature
    application, and their COP rises too little. In each of the 30 cases point A is
    inside and points B and C are below their 10th percentile; point D is below it in
    15. Points C and D have no operating point in any of the cases and
    are compared with the unit at its lowest step, as on this page. Neither check, nor
    the certified population, was used to fit the compressor maps or to choose their
    form.

.. dropdown:: What frost does to points A and B

    Points A and B carry the frost and defrost adjustment at the evaporating
    temperature of their operating points (:ref:`ashpb-frost`). At B the 3.24 kW
    is the mean over frosting and defrost of a machine that delivers 3.95 kW
    frost-free.

    Without the frost and defrost adjustment the same trajectory reads 3.71 at
    A, above the 90th percentile (3.35), and 4.35 at B. With the EnergyPlus
    adjustment at its estimated coil temperature
    (``coil_temperature="correlation"``: from the outdoor air alone, whatever
    the load) it reads 3.21 at A and 3.78 at B, below the 10th percentile at B:
    the unit at B delivers 3.95 kW frost-free and evaporates at −3.50 °C, where
    the estimated coil temperature is −6.95 °C. The adjustment is evaluated at
    the evaporating temperature of the operating point
    (:ref:`the coil temperature <ashp-frost-coil>`): at A the unit keeps 0.89 of
    the correlation's correction, at B 0.71 of it. No coefficient is adjusted to
    move any of this.


.. _air-to-air-fixed-temperatures:

ASHP — fixed temperatures
=========================

.. chart:: xy-chart
    :data: part-load-air
    :name: part-load-air-chart
    :alt: COP of the 3.5 kW ASHP (air-to-air) against its load, one curve for each outdoor temperature, for heating and for cooling. Heating at 7 °C, COP is 3.51 at the maximum, 5.12 at 3.5 kW and 2.95 at the smallest load.

    A 3.5 kW R32 ASHP in steady operation without frost, indoor air at 20 °C
    (heating) and at 27 °C and 47 % relative humidity (cooling). The marks are
    those of the first chart; a grey point marks 3.5 kW.

The curves of the ASHP (air-to-air) are steeper than those of the ASHPB, because
the temperature of the indoor air entering the coil is held and the coil comes
closer to it as the load falls. Each of the six curves rises as the load falls
down to a peak at 29 to 34 % of the maximum, and falls from there to its end: the
compressor loses efficiency as it slows down, and at its lowest speed a fan slows
towards its smallest airflow. The COP at the end of each curve is 39 to 47 % under
the peak. In cooling everything below about 38 % of the maximum lies outside the
data of the compressor maps.

.. dropdown:: Conditions of the sweep and the values behind the curves

    ``validation.analysis.ashp_trend`` runs ``AirSourceHeatPump`` with frost and
    defrost off, so that the sweep isolates what the correlations and heat
    exchangers do as the load moves. The load is the refrigerant-side coil duty
    over its maximum at the same temperatures
    (``AirSourceHeatPump.max_capacity``), and the rated 3.5 kW is the cooling
    capacity for both modes. Cooling is at :ref:`the default room humidity
    <ashp-default-room-humidity>`, 47 %, and its heat is the sensible and the
    latent heat together. The COP divides the heat the indoor air carries by
    the electrical input; that heat differs from the coil duty by at most 1.3 %
    over the six curves. The maximum is the top speed's, 120 rev/s, except in
    heating at +7 °C: there a coil reaches its largest airflow first and
    the ceiling is at 108.4 rev/s (``capacity_binding == "cycle"``).

    From the maximum to the minimum COP falls by 9 to 16 % in heating and by 5 to
    10 % in cooling, against 12 to 19 % for the ASHPB at 7/35, 7/45 and −7/45 °C.
    The maps' data cover the middle of each curve: the flag is clear from
    29–33 % to 92–100 % of the maximum in heating and from 37–39 % to 93–95 % in
    cooling.


What is not modelled
====================

.. admonition:: No on/off operation below the floor
    :class: warning

    Below its modulation floor a real machine cycles on and off. Every start
    pushes the refrigerant pressures away from equilibrium and re-warms the heat
    exchangers, and EN 14825 accounts for that loss with a degradation
    coefficient applied during seasonal integration. The models do not cycle:
    a request no operating point delivers is the unit off, the whole request
    unmet (:mod:`tmhp.min_capacity`). Every figure on this page is the running
    machine; a certified part-load COP is declared at the capacity the unit
    runs at, before any degradation, so a test point without an operating point
    is compared with the unit at its lowest step -- the most efficient operating
    point at the speed floor (:func:`validation.floor.at_lowest_step`, a
    convention of this comparison). What a cycling unit loses at light load is
    not estimated here.

The model fits no penalty in its place: the loss lives in the cycling, which the
running-machine figures leave out. Cuevas & Lebrun observe the low-speed
degradation of the hardware, attribute it to oil starvation, and note that the
manufacturer's own answer is to switch to on/off operation below 35 Hz.

To account for cycling, apply a degradation coefficient to the results
downstream. The published coefficients are not interchangeable. EN 14825
writes ``PLF = 1 − C_d(1 − CR)`` with ``C_d = 0.25``, while Dongellini writes
``f_COP = CR / (1 − C_c + C_c·CR)`` with ``C_c = 0.9``, ``CR`` being the
capacity ratio in both. Each formulation defines its coefficient
differently: do not carry a coefficient from one into the other.


Reproduce
=========

.. dropdown:: The commands behind this page

    .. code-block:: bash

        uv run python -m validation.extraction.keymark_declared     # the certified band
        uv run python -m scripts.validation.part_load_figure        # ASHPB sweep and trajectory, validation/data/part_load_figure/
        uv run python -m validation.analysis.ashp_trend             # ASHP sweep, validation/data/ashp_part_load_sweep.csv
        uv run python -m validation.fixed_boundary_plr.sweep        # internal-state sweep, both models
        uv run python -m validation.fixed_boundary_plr.figure

    The first command needs hplib's certificate records under
    ``validation/evidence/data/hplib/csv/``, which are not in the repository.
    Skip it without them: the commands after it read the certified band from the
    committed ``validation/data/keymark_en14825_summary.csv`` and
    ``validation/data/keymark_a2a_summary.csv``.

.. seealso::

    :doc:`compressor-maps`
        The compressor efficiency maps and the data behind them.
