.. index:: ! part load, ! minimum load

===================
Part-load behaviour
===================

At fixed temperatures the COP of a variable-speed unit rises as the load falls
from the maximum, changes little over the middle of the range and drops at the
smallest load the unit can run at. Below that load the unit is off.

.. chart:: xy-chart
    :data: part-load
    :name: part-load-chart
    :alt: COP of the 9 kW ASHPB (air-to-water) against its load, one curve for each outdoor temperature from −15 to 12 °C. With water leaving at 45 °C and 7 °C outside, COP is 3.10 at the maximum heat, 3.80 at 36 % of it and 3.42 at the smallest load, 13 % of the maximum.

    A 9 kW R32 ASHPB in steady operation with frost and defrost, at a constant
    water flow. The right end of a curve is the most heat the unit delivers: at
    the top speed of the compressor (120 rev/s), or in cold air at the limit of
    the discharge temperature. The open point is its speed floor (15 rev/s). A
    grey point marks 9 kW. Dashed stretches lie outside the data of the
    compressor maps (:doc:`compressor-maps`).


.. _two-different-curves:
.. _panel-a-fixed-temperatures:

What the curves show
====================

- **The highest COP is not at full load.** With water leaving at 45 °C and
  7 °C outside, COP is 3.10 at the maximum heat and 3.80 at 36 % of it. At a
  smaller load the heat exchangers are large for the heat they pass, so the
  evaporating and condensing temperatures move closer together. In colder air
  the peak lies at a higher load: at −7 °C, 44 % of the maximum.
- **Around the peak the curve is flat.** In the same case COP stays within 5 %
  of its peak from 14 to 68 % of the maximum. The water temperature matters
  more: the peak is 4.76 with water at 35 °C and 3.08 at 55 °C.
- **The unit stops at its speed floor.** The smallest load is 12 to 13 % of the
  maximum, or 21 and 23 % in the two cold cases of the next point. The compressor
  is at its lowest speed there and the outdoor fan at its smallest airflow, which
  costs 4 to 11 % of the COP over the last few percent of the load. The unit is off for any smaller request.
- **Hot water in cold air narrows the range.** The discharge gas is then at its
  limit before the compressor is at its top speed. At −15 °C outside with water
  at 45 °C, and at −7 °C with water at 55 °C, the maximum is 6.2 and 6.7 kW, less
  than the rated 9 kW. At −15 °C with water at 55 °C the gas is above its limit
  at every load, so the unit does not run and has no curve.

The rated capacity, or nameplate, is not the top of the range. At the three
conditions 7 °C air with 35 °C water, 7/45 °C and −7/45 °C, 9 kW is 46 %, 46 %
and 80 % of the maximum heat. "Full load" therefore means different things in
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
    for 2 % above the answer to come closer to it, as the figure does. At −7/45 °C
    the discharge temperature reaches ``T_dis_max`` (150 °C for R32) at 115 rev/s,
    before the top speed, and the maximum is 11.2 kW. For ASHP
    (``AirSourceHeatPump``), read the same ceiling from a method:
    ``max_capacity(T0, T_a_room, mode=...)["Q_max [W]"]``.

.. dropdown:: Why the curves have this shape

    **Heat exchangers against the compressor.** Two effects set the shape
    without frost: the heat exchangers grow large relative to the duty, which
    raises COP, in the evaporator until it reaches its smallest approach, and the
    compressor loses efficiency at low speed, which takes some of it back. Their balance
    is measured by ``validation/fixed_boundary_plr/decompose`` on the running cycle:
    with the default maps the same model gains 0.6 % between full load and the speed
    floor (R32, 7 °C air, water entering at 42.5 °C); ASHP, at pressure ratios
    of 2.4 to 2.7 at full load, changes by −3 to +19 %. (These ends are the
    smallest duties that run, where the coil is turned down.) None of these
    shapes is prescribed. The compressor maps take back part of what the heat
    exchangers give, not all of it.

    **The smallest approach of the outdoor coil.** The peak of each curve lies at or
    below the load at which the outdoor coil has come down to the smallest approach
    its superheat admits, 5.5 K (:ref:`fixed-superheat`). With 35 and 45 °C water at
    7 °C and 45 °C water at −7 °C it holds this approach from 32 %, 38 % and 64 % of the
    maximum down. Above that load a smaller duty is carried at a higher evaporating
    temperature. Below it the evaporating temperature stays where it is, and the
    compressor loses efficiency with its speed.

    **Both ends are extrapolated.** The measured R290 scroll behind the maps
    runs from 30 to 110 rev/s, and with 35 or 45 °C water at 7 °C and 45 °C water
    at −7 °C the flag ``efficiency_extrapolated`` is clear from 28 % to 92–94 %
    of the maximum. The maximum and the last stretch above the speed floor, with
    the drop at the end of the curve, are the maps followed past their data.

    **The wet outdoor coil.** Where a curve turns over also depends on the wet
    outdoor coil (:ref:`ashpb-wet-outdoor-coil`): the colder the coil, the more water it condenses from the outdoor air (relative humidity
    0.84 by default), so it adds most at the top speed, and it carries a load at a
    smaller approach than a dry coil does. With a dry coil (``outdoor_wet_coil=False``)
    the +7/45 °C curve comes to the smallest approach at 28 % of its maximum instead of
    38 % and rises at every step down to 26 % of it, from COP 2.85 to a peak of 3.65 at
    26 rev/s; the wet coil adds 8.8 % at the top speed and 4.1 % at the peak.

    **Frost.** The curve at −7 °C air and 45 °C water carries the frost and
    defrost adjustment, which is on by default (:ref:`ashpb-frost`) and follows
    the evaporating temperature of the outdoor coil
    (:ref:`frost at part load <ashp-frost-load>`): it costs more at a higher
    load and eases as the load falls, until the coil reaches its smallest approach, and
    that easing is most of what makes the curve rise below the nameplate duty. Without
    it (``defrost=False``) the same curve reads COP 2.72 at the nameplate duty (73
    rev/s), 2.74 at 75 % of it and 2.41 at the speed floor (19 % of the nameplate):
    within 2 % of its nameplate-duty value down to 53 % of the nameplate, and 11 % under
    it at the end of the curve. With the adjustment the curve
    rises 4.6 % from the nameplate duty to 75 % of it, against 0.8 % without,
    and ends at the floor 9.3 % under its nameplate-duty value, against 11.4 %
    under it without. The low-load end is where the compressor maps are
    extrapolated: at the floor the frosted point runs at 15 rev/s and a pressure
    ratio of 5.3, with an overall efficiency (``eta_ov``) of 0.509 against 0.593
    at the nameplate duty, and a larger share of its electrical input leaves the
    shell as heat (``f_loss``): 0.191 against 0.110. The maps' data start at 30
    rev/s, and below that speed the maps are followed as they are
    (``efficiency_extrapolated``; :doc:`compressor-maps`).

    **Constant entering water.** With the *leaving* water held, the temperature
    the refrigerant has to exceed does not move with the load. With the *entering*
    water held (the last option of the chart, 30 °C), the temperature rise across
    the condenser shrinks with the load and the curve rises further: at 7 °C air
    it peaks at COP 5.02 (3.91 kW, 22 rev/s), 7.7 % above its value at 9 kW, and
    ends at 4.67. The 9 kW point is the same in both cases, 7 °C air and water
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
    above 19 % of rated flow over the whole sweep and the air-side temperature
    drop stays within 5.25 K; the ASHP sweep stays above 23 % and 6.6 K.
    Below the smallest duty that runs the model
    does not run (``failure_reason == "compressor_min_speed"``,
    :mod:`tmhp.min_capacity`): each curve ends at the machine solved
    at the least the floor delivers, and the requests below it have no point.

    At −7 °C air and 45 °C water the floor machine has a COP of 2.07 and
    delivers 1.42 kW (16 % of the nameplate); the requests below it are off.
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
    :alt: Upper plot, COP at the four points of EN 14825. The model rises from 2.99 at A to 7.48 at D, inside the middle 80 % of the certified units. Lower plot, the heat the unit delivers against the heat the point asks for. At D it delivers 3.31 kW where 0.90 kW is required.

    The 9 kW R32 ASHPB sized for a design load of 6 kW, against 9,062 certified
    units. The grey area spans the 10th to the 90th percentile. Average climate,
    low-temperature application.

The modelled trajectory rises monotonically A → D. It sits inside the certified band
at A, C and D and below it at B, by 0.20. The model is between the 25th percentile and
the median at A and D and between the 10th and the 25th percentile at C. At all four
points the outdoor coil runs at the smallest approach its superheat admits, 5.5 K
(:ref:`fixed-superheat`). The certified data were not used to fit the compressor maps or
to choose their form.

At C and D the unit cannot modulate down to the load of the test point and
delivers more, 3.31 kW where 0.90 kW is required at D. Certified units do the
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
    that shape check in 30 and the level check (every point inside its p10–p90)
    in none: in each of them point B is below its 10th percentile and the other three
    points are inside. Points C and D have no operating point in any of the cases and
    are compared with the unit at its lowest step, as on this page. Neither check, nor
    the certified population, was used to fit the compressor maps or to choose their
    form.

.. dropdown:: What frost does to points A and B

    Points A and B carry the frost and defrost adjustment at the evaporating
    temperature of their operating points (:ref:`ashpb-frost`). At B the 3.24 kW
    is the mean over frosting and defrost of a machine that delivers 3.82 kW
    frost-free.

    Without the frost and defrost adjustment the same trajectory reads 3.39 at
    A, above the 90th percentile (3.35), and 4.56 at B. With the EnergyPlus
    adjustment at its estimated coil temperature
    (``coil_temperature="correlation"``: from the outdoor air alone, whatever
    the load) it reads 2.92 at A and 3.73 at B, below the 10th percentile at B:
    the unit at B delivers 3.95 kW frost-free and evaporates at −3.50 °C, where
    the estimated coil temperature is −6.95 °C. The adjustment is evaluated at
    the evaporating temperature of the operating point
    (:ref:`the coil temperature <ashp-frost-coil>`): at A the unit keeps 0.89 of
    the correlation's correction, at B 0.75 of it. No coefficient is adjusted to
    move any of this.


.. _air-to-air-fixed-temperatures:

ASHP — fixed temperatures
=========================

.. chart:: xy-chart
    :data: part-load-air
    :name: part-load-air-chart
    :alt: COP of the 3.5 kW ASHP (air-to-air) against its load, one curve for each outdoor temperature, for heating and for cooling. Heating at 7 °C, COP is 3.22 at the maximum, 4.70 at 3.5 kW and 3.53 at the smallest load.

    A 3.5 kW R32 ASHP in steady operation without frost, indoor air at 20 °C
    (heating) and 27 °C (cooling). The marks are those of the first chart; a grey
    point marks 3.5 kW.

The curves of the ASHP (air-to-air) are steeper than those of the ASHPB, because
the temperature of the indoor air entering the coil is held and the coil comes
closer to it as the load falls. Each of the six curves rises as the load falls
down to a peak near the bottom of its range, and falls over the last stretch,
where a fan slows towards its smallest airflow; the COP at the end of each curve
is 25 to 49 % under the peak. In cooling everything below about 45 % of the
maximum lies outside the data of the compressor maps.

.. dropdown:: Conditions of the sweep and the values behind the curves

    ``validation.analysis.ashp_trend`` runs ``AirSourceHeatPump`` with frost and
    defrost off, so that the sweep isolates what the correlations and heat
    exchangers do as the load moves. The load is the refrigerant-side coil duty
    over its maximum at the same temperatures
    (``AirSourceHeatPump.max_capacity``), and the rated 3.5 kW is the cooling
    capacity for both modes. The COP divides the heat the indoor air carries by
    the electrical input; that heat differs from the coil duty by at most 1.4 %
    over the six curves. The maximum is the top speed's, 120 rev/s, except in
    heating at +2 and +7 °C: there a coil reaches its largest airflow first and
    the ceiling is at 119.7 and 104.6 rev/s (``capacity_binding == "cycle"``).

    From the maximum to the minimum COP rises by 10 to 20 % in heating and by 37 to
    40 % in cooling, against −2 to 16 % for the ASHPB at 7/35, 7/45 and −7/45 °C.
    The maps' data cover the middle of each curve: the flag is clear from
    28–33 % to 91–100 % of the maximum in heating and from 45–47 % to 95–96 % in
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
