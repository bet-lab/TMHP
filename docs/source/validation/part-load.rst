===================
Part-load behaviour
===================

This page exists because the assumption it started from turned out to be wrong,
and the correction changed what the library does.

The assumption was the familiar one: a real inverter heat pump peaks somewhere
around a third of load and falls away below it, so a model whose COP climbs all
the way down must be missing something. The plan was to find the missing
penalty and put it into the compressor efficiency correlations.

.. admonition:: What the certified data actually shows
    :class: important

    Heat Pump Keymark is European third-party certification: an accredited
    laboratory measures to the standard and the declared values are published.
    Reading 18,106 certified records for 9,162 air-to-water models from 169
    manufacturers:

    .. list-table::
        :header-rows: 1
        :widths: 12 14 12 14 16 16 16

        * - Point
          - Outdoor air
          - Part load
          - COP p10
          - p25
          - **median**
          - p75
        * - A
          - −7 °C
          - 0.88
          - 2.61
          - 2.78
          - **2.99**
          - 3.18
        * - B
          - +2 °C
          - 0.54
          - 4.13
          - 4.35
          - **4.53**
          - 4.78
        * - C
          - +7 °C
          - 0.35
          - 5.37
          - 5.74
          - **6.16**
          - 6.56
        * - D
          - +12 °C
          - 0.15
          - 6.40
          - 7.19
          - **7.88**
          - 8.51

    Declared COP rises monotonically from A to D. **97.3 %** of models declare a
    higher COP at the lightest test point than at the next one up, and 96.9 %
    rise at every single step. The roll-over is not there.

    Low-temperature application, average climate. The table is
    ``validation/data/keymark_en14825_summary.csv``, which is committed.
    Rebuilding it with
    ``uv run python -m validation.extraction.keymark_declared`` needs the
    certificate records themselves: copy the ``input/csv`` directory of
    `hplib <https://github.com/FZJ-IEK3-VSA/hplib>`_ to
    ``validation/evidence/data/hplib/csv/``. That directory is not in the
    repository; without it the command stops with an error that says so.

The reason is straightforward once stated: EN 14825 lowers the flow temperature
as it lowers the load — 34/30/27/24 °C from A to D for underfloor heating — so
the lift falls together with the duty. The heat exchangers also become large
relative to the duty. Both effects push COP up. (This is also why "W35" and
"W55" name an *application* and not a fixed flow temperature; reading them as
fixed would put three of the four points at the wrong boundary condition.)

So the goal changed: not to manufacture a roll-over, but to carry the low-speed
loss that is genuinely measured, at the size it is measured, and to say plainly
what is not modelled. The low-speed loss of the default compressor maps is that
of one measured R290 scroll between 30 and 110 rev/s (:doc:`defaults`); below
30 rev/s the maps are followed as they are, an extrapolation. The maps were
fitted to those compressor measurements and their axes chosen on them (#218);
the certified trajectory below was used for neither.


Two different curves
====================

.. figure:: ../_static/validation_part_load.svg
    :alt: Left, system COP against the heat delivered as a share of the
        maximum at the same temperatures, for three conditions, from the
        compressor's top speed (left) to its speed floor (right). Each curve
        rises towards the floor (the two +7 °C curves peak above it), a
        diamond on each marks where the 9 kW nameplate duty falls, and the
        stretches outside the
        compressor-map data are dashed. Right, the EN 14825 test-point
        trajectory against the certified Keymark band.
    :align: center
    :width: 100%

    **(a)** Load falls, temperatures held; the horizontal axis is the heat
    delivered over the maximum the same machine delivers at those temperatures,
    the diamonds mark the 9 kW nameplate, and dashed stretches lie outside the
    compressor maps' data. **(b)** Load and flow temperature fall together, as
    the certification standard specifies, over the design heating demand. These
    are not the same question and they do not have the same answer.

Panel (a) — fixed temperatures
------------------------------

Hold the source and sink where they are and move the load over the machine's
whole speed range, from the compressor's speed floor (15 rev/s) to its top speed
(120 rev/s). The horizontal axis is the heat the machine delivers as a share of
what it delivers *at the same temperatures at its top speed* (``Q_max [W]``).
That is a different denominator from the 9 kW nameplate: the nameplate is a
label attached to one rating point, not a ceiling. A diamond on each curve marks
where 9 kW falls. An earlier version of this figure stopped at the nameplate and
so showed only the part of each curve at or below the 9 kW duty. With the
shipped compressor maps the 9 kW R32 air-to-water model covers these ranges:

.. list-table::
    :header-rows: 1
    :widths: 28 24 24 24

    * - Air / water
      - Minimum capacity (15 rev/s, the least the floor delivers)
      - Maximum capacity (120 rev/s)
      - 9 kW as a share of the maximum
    * - +7 °C / 35 °C
      - 2.49 kW
      - 19.51 kW
      - 46 %
    * - +7 °C / 45 °C
      - 2.45 kW
      - 19.46 kW
      - 46 %
    * - −7 °C / 45 °C
      - 1.43 kW
      - 11.61 kW
      - 78 %

Frost and defrost are on, as shipped, so the heat is the mean over the frost
and defrost cycle (:ref:`ashpb-frost`). The maximum is the heat of the top speed;
asking for more returns the same point. At −7 °C the maximum is 11.61 kW against
19.46 kW at +7 °C and the same water temperature, so there the nameplate is
closer to the top of the range.

.. list-table::
    :header-rows: 1
    :widths: 22 18 24 18 18

    * - Air / water
      - COP at maximum
      - COP at 9 kW (speed)
      - COP at minimum
      - Change, maximum to minimum
    * - +7 °C / 35 °C
      - 3.68
      - 4.65 (50 rev/s)
      - 4.28
      - +16.4 %
    * - +7 °C / 45 °C
      - 3.09
      - 3.75 (51 rev/s)
      - 3.41
      - +10.4 %
    * - −7 °C / 45 °C
      - 2.06
      - 2.28 (90 rev/s)
      - 2.08
      - +0.8 %

Every curve peaks above its floor, falls from there to the end of the curve,
and below that the unit is off. At +7 °C the COP peaks with 35 °C water at 20 %
of the maximum, 11.1 % above the end of the curve, and with 45 °C water at 36 %
of the maximum (39 rev/s), 11.2 % above it; at −7/45 °C it peaks at 44 % of the
maximum (48 rev/s), 16.2 % above it. Up to its peak each curve rises at every
step of the sweep but one step down of less than 0.1 % at 7/45 °C (at 58 % of
the maximum). Most of the fall is the last step, onto the floor: 8.8 %, 8.9 %
and 11.9 % of the COP. There the compressor is on its speed floor and the only
operating points of the smallest requests turn the outdoor fan down towards its
smallest airflow, which a request runs at since #278 (no minimum output is set
beforehand, :mod:`tmhp.min_capacity`). At +7 °C the rise lies above the
nameplate: from the maximum to the 9 kW duty COP rises by 26.5 %, 21.4 % and
10.3 % at the three conditions, and from the 9 kW duty to the end of the curve it
changes by −8.0 %, −9.0 % and −8.6 %.

The same numbers on the nameplate axis, the way this page used to give them:
the model loses 8.0 % between the 9 kW duty and the speed floor (which delivers
2.49 kW, 28 % of the nameplate) at 7 °C air / 35 °C water, and loses 9.0 % at
7/45 °C. At −7/45 °C it loses 8.6 % (COP 2.28 at the nameplate duty, 2.39 at
75 % of it, 2.08 at the floor, which delivers 1.43 kW, 16 % of the nameplate).

The dashed stretches are where the default compressor maps are evaluated
outside their data (``efficiency_extrapolated``; :doc:`defaults`). The measured
R290 scroll behind the maps runs from 30 to 110 rev/s, and on these three curves
the flag is clear from 28–30 % to 92 % of the maximum; both ends of every curve,
the top speed and the last stretch above the speed floor, are the maps followed
past their data. Read the two ends accordingly: the fall over the last stretch,
in particular, is an extrapolation.

Which water temperature is held matters as much as the denominator. The curves
above hold the *leaving* water, so the water temperature the refrigerant has to
exceed does not move with the load. Holding the *entering* water instead (7 °C
air, water entering at 30 °C at the same flow, which is the 7/35 °C point at the
9 kW duty) lets the rise across the condenser shrink with the load. That curve
peaks above its floor as well, at COP 5.16 (3.12 kW, 17 rev/s), 10.8 % above the
9 kW duty, and ends at COP 4.66 at its floor, 0.3 % above the 9 kW duty (8.0 %
under it with the leaving water held). The entering side is also
what the air-to-air model holds (the indoor air entering the coil), which is why
its curves, further down this page, rise further. These rows are in
``validation/data/part_load_figure/entering_water.csv`` and are not drawn.

.. admonition:: Getting the maximum capacity of a machine
    :class: note

    A request above what the machine can deliver is answered at the top speed
    rather than refused. ``AirSourceHeatPumpBoiler.analyze_steady`` then returns
    the heat of the top speed with ``capacity_clamped == "max"`` and
    ``capacity_binding == "compressor"``, that heat as ``Q_max [W]``, and the
    request as ``Q_request [W]``; a larger request gives the same point. Below
    the ceiling ``Q_max [W]`` is NaN, so the maximum at a condition is read from
    a deliberately large request (the figure uses three times the nameplate,
    ``scripts.validation.part_load_figure.maximum_capacity``). When another
    limit binds before the compressor's top speed, ``capacity_binding`` names it
    (``discharge_temperature`` or ``condensing_temperature``, for example) and
    the heat is that limit's. The air-to-air ``AirSourceHeatPump`` has the
    same ceiling as a method: ``max_capacity(T0, T_a_room, mode=...)["Q_max [W]"]``.

The −7/45 °C curve carries the frost and defrost adjustment, which is on by
default (:ref:`ashpb-frost`) and follows the evaporating temperature of the
outdoor coil (:ref:`frost at part load <ashp-frost-load>`): it costs more at a
higher load and eases as the load falls, and that easing is what makes the curve
rise below the nameplate duty. Without it (``defrost=False``) the same curve
reads COP 2.71 at the nameplate duty (74 rev/s), 2.75 at 75 % of it and 2.41 at
the speed floor (19 % of the nameplate): within 2 % of its nameplate-duty value
down to 34 % of the nameplate, and 11 % under it at the end of the curve, where
the outdoor fan is turned down. With the adjustment the curve rises 5.0 % from
the nameplate duty to 75 % of it, against 1.2 % without, and ends at the floor
8.6 % under its nameplate-duty value, against 11.0 % under it without. The
low-load end is where the compressor maps are extrapolated: at the floor the
frosted point runs at 15 rev/s and a pressure ratio of 5.3, with an overall
efficiency (``eta_ov``) of 0.510 against 0.592 at the nameplate duty, and a
larger share of its electrical input leaves the shell as heat (``f_loss``):
0.190 against 0.110. The maps' data start at 30 rev/s, and below that speed the maps
are followed as they are (``efficiency_extrapolated``; :doc:`defaults`).

Two effects set the frost-free shapes: the heat exchangers grow large relative
to the duty, which raises COP, and the compressor loses efficiency at low
speed, which takes some of it back. Their balance is measured by
``validation/fixed_boundary_plr/decompose`` on the running cycle: with the
shipped maps the same model gains 0.8 % between full load and the speed floor
(R32, 7 °C air, water entering at 42.5 °C); the air-to-air model, at pressure
ratios of 2.4 to 2.6 at full load, changes by −6 to +22 %. (These ends are the
smallest duties that run, where the coil is turned down; before #278 the floor
was the most efficient floor machine, and the gains were 7.4 % and +22 to
+35 %.) (Until #274 the study also froze the three efficiencies at
their full-load values, which gained 19.8 %: the heat exchangers alone. A
model takes no efficiencies of its own since then.) None of these shapes is
prescribed.

Below the floor the curves end: the requests there have no operating point and
the unit is off (see the note below). Above the speed floor the compressor maps
take back part of what the heat exchangers give, not all of it. What turns the
+7/45 °C curve over at 36 % of the maximum is the wet outdoor coil
(:ref:`ashpb-wet-outdoor-coil`): the colder the coil, the more water it
condenses from the outdoor air (relative humidity 0.84 by default), so it adds
most at the top speed. With a dry coil (``outdoor_wet_coil=False``) the same
curve rises at every step down to the speed floor, from COP 2.84 to a peak of
3.67 at 16 rev/s, before its own turned-down end; the wet coil adds 8.8 % at the
top speed and 3.3 % at the peak. Neither shape is a rule of the model: the
type-specific compressor model shipped before the present maps (#217) lost more
at low speed, and with it these curves turned over well above the floor.

.. admonition:: Below the speed floor the model does not run, and says so
    :class: note

    Once the compressor can go no slower the model cannot follow a smaller
    request. Each operating point the search tries is closed on the heat it
    actually delivers at that speed rather than on the heat that was asked
    for, so a request below the least of those deliveries has no operating
    point. (Closing the tank-side condenser on the request instead made the
    condensing temperature follow a request the machine could not meet, and
    the reported COP rose as the request fell.)

    Earlier versions matched a sub-floor request anyway by starving the outdoor coil --
    the operating-point search minimised absolute electrical input, and among
    candidates that all sat at the speed floor the one delivering *less* heat
    also drew less power, so the outdoor fan was driven to its 5 % bound and the
    air-side temperature drop reached 17 K against a catalogue maximum near 8 K.
    The search compares candidates on electrical input per unit of heat
    delivered and rejects any that fall short of the request
    (:mod:`tmhp._opt_utils`), and since #278 it never runs a floor candidate that
    delivers *more* than the request either: there is no minimum output set
    beforehand, and a request runs wherever an operating point delivers it --
    at the bottom of the range that is a point with the outdoor fan turned down
    towards its smallest airflow (15 % of rated by default). A request no
    operating point delivers is the unit off, ``capacity_clamped == "min"``, with
    the least the floor was found to deliver in ``Q_min [W]``: the *requested*
    part-load ratio and that capacity ratio are two different numbers, and the
    output carries both.

    Under the same conditions as before (air 7 °C, water entering at 42.5 °C,
    9 kW R32) the outdoor fan now stays above 19 % of rated flow over the whole
    sweep and the air-side temperature drop stays within 5.20 K; the air-to-air
    sweep stays above 34 % and 6.6 K (50 %, 3.92 K, 41 % and 6.6 K before #278,
    when the turned-down points were not run). Below the smallest duty that runs the model
    does not run (``failure_reason == "compressor_min_speed"``,
    :mod:`tmhp.min_capacity`): in panel (a) each curve ends at its floor (the
    triangle, the machine solved at the least the floor delivers), the requests
    below it have no point, and they are excluded from every trend verdict.

    At −7 °C air and 45 °C water the floor machine has a COP of 2.08 and
    delivers 1.43 kW (16 % of the nameplate); the requests below it are off. They used to fail with ``hx_not_converged``: the outdoor-approach
    search probed only the ends of its range and missed the narrow band of
    approaches the fan can serve, which is now solved from the coil's capacity
    margins at the fan flow limits.

Panel (b) — the certification trajectory
----------------------------------------

This is the curve that has to match. The modelled trajectory rises
monotonically A → D and sits inside the certified band at all four points.
Points A and B carry the frost and defrost adjustment at the evaporating
temperature of their operating points (:ref:`ashpb-frost`).

.. list-table::
    :header-rows: 1
    :widths: 10 18 16 16 18 22

    * - Point
      - Condition
      - Required load
      - Delivered
      - TMHP COP
      - Keymark median (p10–p90)
    * - A
      - −7 °C / 34 °C
      - 5.28 kW
      - 5.28 kW
      - 2.99
      - 2.99 (2.61–3.35)
    * - B
      - +2 °C / 30 °C
      - 3.24 kW
      - 3.24 kW
      - 4.13
      - 4.53 (4.13–5.01)
    * - C
      - +7 °C / 27 °C
      - 2.10 kW
      - 2.85 kW
      - 5.83
      - 6.16 (5.37–6.82)
    * - D
      - +12 °C / 24 °C
      - 0.90 kW
      - 3.31 kW
      - 7.47
      - 7.88 (6.40–8.97)

The model sits between the 25th percentile and the median at A, C and D, and
just above the 10th percentile at B. With the frost adjustment at the coil
temperature of the correlation, before #280, B sat between the 25th
percentile and the median as well.

.. admonition:: What the study's 30 cases say
    :class: note

    The EN 14825 study behind :doc:`defaults` runs this trajectory for 30
    cases (capacity, refrigerant, sizing ratio, two applications). Its shape
    check counts the number of cases whose COP(D)/COP(A) lies inside the
    certified population's p10–p90. On the study's 30 cases the present
    defaults pass that shape check in 30 and the level check (every point
    inside its p10–p90) in 19; in each of the other eleven, point B is below
    its 10th percentile. Points C and D have no operating point in any of the
    cases (#278) and are compared with the unit at its lowest step, as on this
    page. Neither check, nor the certified population,
    was used to fit the compressor maps or to choose their form (#218).

Without the frost and defrost adjustment the same trajectory reads 3.41 at A,
above the 90th percentile (3.35), and 4.71 at B. With the EnergyPlus
adjustment at its own coil temperature (``coil_temperature="correlation"``:
the coil of a unit running flat out, whatever the load) it reads 2.92 at A
and 3.79 at B, below the 10th percentile at B: the unit at B delivers
3.83 kW frost-free and evaporates at −1.84 °C, where the correlation puts its
coil at −6.95 °C. The adjustment is evaluated at the evaporating temperature
of the operating point (:ref:`the coil temperature <ashp-frost-coil>`): at A
the unit keeps 0.86 of the correlation's correction, at B 0.63 of it. No
coefficient is adjusted to move any of this.

.. admonition:: One result nobody put in by hand
    :class: note

    Look at the *delivered* column. At points C and D the modelled machine
    cannot modulate down to the required load and delivers more than the test
    point asks for — 3.31 kW where 0.90 kW is required. (At B the 3.24 kW is
    the mean over frosting and defrost of a machine that delivers 3.83 kW
    frost-free; with the larger displacement of before November 2026 B was on
    the speed floor as well.)

    Certified machines do the same thing. 55 % of Keymark records declare a
    *higher* heat output at point D than at point C, which is the signature of
    a machine sitting on its modulation floor. TMHP reproduces that structure
    from the speed floor alone; nothing was added to produce it.


Air-to-air — fixed temperatures
-------------------------------

.. figure:: ../_static/validation_ashp_part_load.svg
    :alt: System COP (heating, left) and EER (cooling, right) of the 3.5 kW
        air-to-air model against the refrigerant-side coil duty as a share of
        its maximum at the same temperatures, at three outdoor temperatures each, with a diamond
        on each curve where the 3.5 kW nameplate falls and the stretches outside
        the compressor-map data dashed.
    :align: center
    :width: 100%

    The 3.5 kW R32 air-to-air model at fixed temperatures, heating (indoor air
    20 °C) and cooling (27 °C), from the maximum capacity (right) to the speed
    floor (left end of each curve). Diamonds mark the 3.5 kW nameplate; dashed
    stretches lie outside the compressor maps' data.

The air-to-air model (``AirSourceHeatPump``, 3.5 kW R32) is swept the same way by
``validation.analysis.ashp_trend``, with the running machine and frost and
defrost off (the sweep isolates what the correlations and heat exchangers do as
the load moves), from the maximum capacity down to below the speed floor. The
horizontal axis is the refrigerant-side coil duty over its maximum at the same
temperatures (``AirSourceHeatPump.max_capacity``), and the nameplate is the
3.5 kW cooling capacity for both duties. The COP and EER divide the heat the
indoor air carries by the electrical input; that heat differs from the coil duty
by at most 1.3 % over the six curves. The maximum is the top speed's, 120 rev/s,
except in heating at +2 and +7 °C: there a coil reaches its largest airflow
first and the ceiling is at 119 and 104 rev/s (``capacity_binding == "cycle"``).

.. list-table::
    :header-rows: 1
    :widths: 20 14 14 16 12 12 12

    * - Condition
      - Minimum capacity
      - Maximum capacity
      - 3.5 kW as a share of the maximum
      - COP at minimum
      - COP at 3.5 kW
      - COP at maximum
    * - Heating, −7 °C
      - 0.71 kW
      - 5.61 kW
      - 62 %
      - 3.04
      - 3.38
      - 2.60
    * - Heating, +2 °C
      - 0.89 kW
      - 6.91 kW
      - 51 %
      - 3.36
      - 4.25
      - 2.84
    * - Heating, +7 °C
      - 1.00 kW
      - 6.91 kW
      - 51 %
      - 3.55
      - 4.80
      - 3.28
    * - Cooling, 35 °C
      - 0.89 kW
      - 5.93 kW
      - 59 %
      - 3.53
      - 4.09
      - 2.20
    * - Cooling, 30 °C
      - 0.91 kW
      - 6.09 kW
      - 57 %
      - 4.02
      - 4.73
      - 2.46
    * - Cooling, 25 °C
      - 0.90 kW
      - 6.25 kW
      - 56 %
      - 3.78
      - 5.51
      - 2.76

Each of the six curves rises as the load falls down to a peak near the bottom of
its range, and falls over the last stretch, where the only operating points of a
smaller request turn a fan down towards its smallest airflow (#278: a request
runs wherever an operating point delivers it); the COP at the end of each curve
is 27 to 48 % under the peak. From the maximum to the minimum COP rises by 8 to
18 % in heating and by 37 to 63 % in cooling, against 1 to 16 % for the
air-to-water curves above. At 3.5 kW, heating at +7 °C goes from COP 3.28 at the
maximum to 4.80 at the nameplate and 3.55 at the minimum, and cooling at 35 °C
from 2.20 to 4.09 and 3.53. The maps' data cover the middle of each curve: the
flag is clear from 27–32 % to 92–100 % of the maximum in heating and from 45–46 %
to 94–96 % in cooling, so in cooling everything below about 45 % of the maximum,
the rise to the peak and the fall after it, is extrapolated.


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

This is not an oversight to be patched with a fitted penalty. Cuevas & Lebrun
make the same point from the hardware side: they observe the low-speed
degradation, attribute it to oil starvation, and note that the manufacturer's
own answer is to switch to on/off operation below 35 Hz rather than keep
modulating. The loss lives in the cycling, and the cycling is what the
running-machine figures leave out.

For anyone who adds a degradation of their own downstream: the published
coefficients are not interchangeable. EN 14825 writes
``PLF = 1 − C_d(1 − CR)`` with ``C_d = 0.25``, while Dongellini writes
``f_COP = CR / (1 − C_c + C_c·CR)`` with ``C_c = 0.9``. Carrying a coefficient
from one formulation into the other means something different by it.

Likewise the horizontal axis. EN 14825 divides by the *design heating demand*,
a quantity that does not depend on temperature; Kinab and Dongellini divide by
the full-load capacity at the same temperature, which does. The two differ by
roughly a factor of 1.44 over the −7 to +12 °C range, so plotting both on one
axis produces a figure that means nothing. Panel (a) and panel (b) above use
different denominators for exactly this reason, and are labelled accordingly.
Panel (a)'s denominator is the maximum capacity at the same temperatures, which
is not the nameplate either: the nameplate is 46 %, 46 % and 78 % of it at the
three conditions of panel (a), so "full load" on a nameplate axis is not the top
of the machine's range.


Reproduce
=========

.. code-block:: bash

    uv run python -m validation.extraction.keymark_declared     # the certified band
    uv run python -m scripts.validation.part_load_figure        # both panels, and validation/data/part_load_figure/
    uv run python -m validation.analysis.ashp_trend             # air-to-air sweep, validation/data/ashp_part_load_sweep.csv
    uv run python -m scripts.validation.ashp_part_load_figure   # the air-to-air figure
    uv run python -m validation.fixed_boundary_plr.sweep        # internal-state sweep, both models
    uv run python -m validation.fixed_boundary_plr.figure

The first command needs hplib's certificate records under
``validation/evidence/data/hplib/csv/``, which are not in the repository (see
the box at the top of this page). Skip it without them: the commands after it
read the certified band from the committed
``validation/data/keymark_en14825_summary.csv`` and
``validation/data/keymark_a2a_summary.csv``.

.. seealso::

    :doc:`defaults`
        The compressor efficiency maps and the data behind them.
