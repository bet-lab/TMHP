===========
Indoor coil
===========

The cooling results of :doc:`ashp-parity` run the ASHP (air-to-air) with a wet
indoor coil at its default conductance, and lie 1.6 % above the Daikin
catalogues on average. This page shows what each of the two does to them, on the
same catalogue rows:

- **Dehumidification removes most of the mean error of a dry coil and widens the
  spread between the units.** A dry coil lies 7.8 % below the catalogues. With the
  room humidity of each row the bias is +1.6 %, from −10.9 % for the smallest unit
  to +19.6 % for the largest, and the mean absolute error rises from 8.8 to 10.4 %.
- **The default conductance grows with the size of the unit; the one the
  catalogues imply hardly does.** The implied conductance is the one at which the
  model gives the published sensible heat ratio. In the wet coil it narrows the
  spread between the units from 30.5 to 20.5 points, moves the mean to −1.1 % and
  lowers the mean absolute error to 7.5 %.

Both studies are diagnoses. Every parity result uses the wet coil, at the room
humidity of its row, and the default conductance. The cooling rows speak against
that conductance. The heating rows do not: there every rule fitted to the implied
values takes the mean further from the catalogue and raises the mean absolute
error.


Cooling and latent load
=======================

A catalogue publishes the total cooling capacity, and part of it is
dehumidification. The sensible heat ratio (SHR) is the share that cools the air.
Each cooling row is therefore run at the indoor dry bulb and wet bulb its
catalogue prints, not at the :ref:`default room humidity
<ashp-default-room-humidity>`, and the model's coil condenses water below the dew
point of the room (:ref:`ashp-wet-coil`). The comparison is a dry coil
(``RH_room=0``), which carries the whole capacity as sensible heat.

.. chart:: xy-chart
    :data: indoor-coil-shr
    :name: indoor-coil-shr-chart
    :alt: Upper plot, sensible heat ratio of five units by rated capacity. The catalogue falls from 0.94 at 2.0 kW to 0.66 at 5.0 kW and the wet coil from 0.88 to 0.73. Lower plot, COP bias. The dry coil runs from −14.2 to +2.6 % and the wet coil from −10.9 to +19.6 %.

    The five Daikin units over the same 36 cooling points each, with the dry and
    with the wet indoor coil at the default conductance. Every value is the mean
    of a unit.

The wet coil follows the published ratio, but less steeply: it dries the air too
much in the smallest unit and too little in the largest. The COP bias rises with
the size of the unit for either coil, and more with the wet one.

**The published ratio of the two Fujitsu units is not reproduced.** Their tables
hardly change it with the room state, and the wet coil moves their COP away
from the catalogue. They are shown but not scored.

.. dropdown:: Results by published sensible heat ratio

    .. list-table:: Daikin cooling points with the dry and the wet indoor coil, by published sensible heat ratio
        :name: validation-daikin-wet-coil
        :header-rows: 1
        :widths: 22 12 16 16 17 17

        * - Published SHR
          - Points
          - Published SHR, mean
          - Model SHR, wet coil
          - COP bias, dry coil
          - COP bias, wet coil
        * - below 0.75
          - 79
          - 0.67
          - 0.74
          - −1.9 %
          - +13.3 %
        * - 0.75 to 0.95
          - 76
          - 0.85
          - 0.83
          - −11.6 %
          - −5.7 %
        * - 0.95 and above
          - 25
          - 0.98
          - 0.93
          - −14.8 %
          - −13.2 %
        * - all
          - 180
          - 0.79
          - 0.81
          - −7.8 %
          - +1.6 %

    The heating rows have no latent component. The catalogues print the sensible
    and the total capacity; the ratio is their quotient, rounded to two decimals.
    The wet pass runs at the indoor dry bulb and wet bulb each row is published
    at, and is the parity result, row for row. The model's ratio is taken net of
    the indoor fan's heat, as the published capacities are.

.. dropdown:: How close the sensible heat ratio comes, row by row

    The wet coil gives 0.81 against the published 0.79 on average, with a mean
    absolute difference of 0.051 and a correlation of *r* = 0.93 over the 180
    rows; single rows differ by −0.16 to +0.09. It moves less with the size of
    the unit than the catalogue does: 0.06 low for the 2.0 kW unit (0.88 against
    0.94), 0.08 high for the 5.0 kW unit (0.73 against 0.66). Put as a
    temperature: over the 172 rows that publish a ratio below 1, the model's
    evaporating temperature is on average 1.0 K above the coil temperature at
    which its own coil line gives the published ratio (−2.2 to +3.6 K by row;
    0.6 K below it for the 2.0 kW unit, 3.0 K above for the 5.0 kW unit). The
    band at 0.95 and above is not a dry band: 17 of its 25 rows publish a ratio
    below 1, and the model's coil condenses water on 24 of them.

.. dropdown:: What the wet coil does to the COP

    Over these rows the wet coil runs its evaporator 3.2 K warmer than
    the dry one for the same total heat and draws 8.6 % less — less on 179 of the
    180 rows, and the same on the one whose coil stays dry, which is what these
    conditions give and not a property of a wet coil (:ref:`ashp-wet-coil`). The bias goes from −7.8 % to +1.6 % and the mean
    absolute error from 8.8 % to 10.4 %: the mean moves towards the catalogue,
    the rows on average away from it. The rise is not even. It grows with the
    latent load — 15.2 points where the published ratio is below 0.75, 1.6 points
    at 0.95 and above — so the wet coil passes the catalogue at one end and stays
    low at the other: +13.3 % where the published ratio is below 0.75, −13.2 % at
    0.95 and above, and the correlation of the bias with the ratio goes from
    *r* = −0.84 to −0.93. By unit the dry coil runs from −14.2 % (2.0 kW) to
    +2.6 % (5.0 kW) and the wet coil from −10.9 % to +19.6 %: closer to the
    catalogue for the three smaller units, further from it for the two largest.

    Leaving the dehumidification out would therefore lower the cooling results of
    :doc:`ashp-parity` by 9.4 points on average. It makes little difference to the
    rows with the least latent load, which run 13 to 15 % low with either coil.
    The study does not say where that comes from, nor why the
    wettest rows pass the catalogue: the indoor coil's default conductance (the
    nameplate over a rating-point LMTD of 6.5 K, a fixed ratio to the capacity
    not derived for a wet coil), the outdoor coil, the compressor level and the
    airflow all enter. A third of the size trend is the indoor coil's default: a
    conductance solved from each row's published ratio is nearly constant within
    a unit (1.8–3.3 % scatter over its rows) and runs from 382 W/K (2.0 kW) to
    337 W/K (5.0 kW), where the default gives 308 to 769 W/K; with it the spread
    of the unit biases goes from 30.5 to 20.5 points.

    As a sensitivity, not a calibration (the coil given as a rating-point LMTD of
    13 K and of 3.25 K): with the indoor coil's rated conductance halved the
    wet-coil bias is −4.5 % and the ratio 0.70 (0.09 low); doubled, +3.6 % and
    0.85 (0.07 high). A smaller coil runs colder, which lowers the ratio and the
    COP together: the three values show that trade-off, and none of them is a best
    one.

.. dropdown:: The capacity the comparison runs at

    The harness passes the published capacity as the request, which the model
    takes as the heat of the coil, before the indoor fan's heat; the published
    capacity is the net one. Over the wet rows the room therefore receives 20.0
    W (0.61 %) less than published on average, and more than 1 % less on no row.
    With the request raised until the net delivery is the published capacity
    (20.0 W more on average) the COP is 0.11 % lower: the bias is −8.0 % dry
    and +1.5 % wet, on all 180 rows, and nothing above turns on the difference.
    The coil temperature a published ratio implies is computed with that ratio
    taken as the coil's own; putting the ratio on the coil's boundary with the
    model's fan heat raises it by 0.04 K on average.

.. dropdown:: The two Fujitsu units

    The manual prints the indoor condition of its cooling tables as six dry bulb
    / wet bulb pairs, and the 144 cooling rows of the two units are run both ways
    as well. They are shown but not scored (AHRI 210/240; the manual states neither
    what its input power includes nor whether its capacities are net of the
    indoor fan's heat), and nothing of theirs enters a figure above.

    .. list-table:: Fujitsu cooling points, shown but not scored, with the dry and the wet indoor coil
        :name: validation-fujitsu-wet-coil
        :header-rows: 1
        :widths: 22 12 16 16 17 17

        * - Unit
          - Points
          - Published SHR, mean
          - Model SHR, wet coil
          - COP bias, dry coil
          - COP bias, wet coil
        * - ASUH09LPAS
          - 72
          - 0.66
          - 0.76
          - +6.5 %
          - +10.0 %
        * - ASUH12LPAS
          - 72
          - 0.69
          - 0.74
          - +15.7 %
          - +21.4 %

    The wet coil raises these as well, from a dry-coil bias above zero for both
    units: here it moves the model away from the catalogue (mean absolute error
    16.0 % dry, 20.1 % wet). The model does not reproduce the published ratio.
    The published ratio lies between 0.58 and 0.74 on 138 of the 144 rows and
    hardly follows the room state; the model's ratio follows it. The two
    correlate weakly (*r* = 0.29, mean absolute difference 0.135). On 18 rows
    the published ratio is one that a straight coil line cannot give at the
    row's room state: on 10 it lies below the line's lowest ratio, and on 8
    inside the step the line takes at the triple point, below which the water
    leaves as frost with the latent heat of sublimation.


Indoor coil conductance
=======================

The rated conductance of the indoor coil is the nameplate over a rating-point
LMTD of 6.5 K by default (``LMTD_iu_rated``), a fixed ratio not derived from
data. The catalogues allow a second estimate: the published ratio of a cooling
row and its room state fix the coil temperature at which the model gives that
ratio, and the published airflow then fixes the conductance that carries the row's
heat. No compressor enters that step.

.. chart:: xy-chart
    :data: indoor-coil-conductance
    :name: indoor-coil-conductance-chart
    :alt: Indoor conductance of five units by rated capacity. The default rises from 308 to 769 W/K. The conductance that the catalogue implies stays between 337 and 444 W/K.

    The conductance at which the model's wet coil gives the published sensible
    heat ratio, median of the rows of each unit, and the default.

For the two smallest units the default is 13 to 19 % below the implied value; for
the 5.0 kW unit it is 2.3 times the implied value.

.. chart:: xy-chart
    :data: indoor-coil-scan
    :name: indoor-coil-scan-chart
    :alt: COP bias against the indoor conductance as a multiple of the default. For all five units together the wet-coil cooling bias goes from −4.5 % at half the default to +4.0 % at ten times it, the dry-coil bias from −21.3 to −2.6 % and the heating bias from −10.2 to +4.7 %. All curves are flat above three times the default.

    COP bias of the Daikin units at multiples of the default indoor conductance.
    The switch shows one unit at a time.

A larger coil raises the COP, but above about three times the default it adds
almost nothing. In cooling the smallest unit stays low at every multiple, and the
largest, with the wet coil, stays high. In heating the mean is close to the
catalogue at the default, and from twice the default up every unit runs high.

Five rules fitted to the implied values all lower the parity results, in cooling
and in heating. In heating they raise the mean absolute error. In cooling four of
the five lower it, and the same four lower it over the two together. No rule replaces the default, which was not chosen by catalogue COP
(:doc:`defaults`).

**Limits.** One family of five wall-mounted units of one manufacturer. The
ratio is published to two decimals. One value per unit to that rounding is
also what a table computed with a fixed bypass factor would give; the study
cannot tell that from a measured one. The fan heat is the model's rated fan
power, not a published one, and on 60 of the 180 rows the model runs its
indoor fan below the published airflow. The coil of the model has one surface
temperature, equal to the evaporating temperature, and the tables print no
refrigerant temperature to test that with. The heating tables print nothing
to solve a heating conductance from.

.. dropdown:: The implied conductance of each unit

    .. list-table:: Indoor conductance at which the model's wet coil prints the published sensible heat ratio
        :name: validation-implied-indoor-conductance
        :header-rows: 1
        :widths: 22 11 15 12 15 13 12

        * - Unit
          - Nameplate
          - Published indoor airflow
          - Rows solved
          - Conductance of the published ratio
          - Default (6.5 K)
          - Default / solved
        * - FTXM20A / RXM20A
          - 2.0 kW
          - 0.172 m³/s
          - 29 of 36
          - 382 W/K
          - 308 W/K
          - 0.81
        * - FTXM25A / RXM25A
          - 2.5 kW
          - 0.198 m³/s
          - 35 of 36
          - 444 W/K
          - 385 W/K
          - 0.87
        * - FTXM35A / RXM35A
          - 3.5 kW
          - 0.207 m³/s
          - 36 of 36
          - 432 W/K
          - 538 W/K
          - 1.25
        * - FTXM42A / RXM42A
          - 4.2 kW
          - 0.223 m³/s
          - 36 of 36
          - 359 W/K
          - 646 W/K
          - 1.80
        * - FTXM50A / RXM50A
          - 5.0 kW
          - 0.233 m³/s
          - 36 of 36
          - 337 W/K
          - 769 W/K
          - 2.28

    172 of the 180 rows publish a ratio below 1 and are solved; the other 8
    publish 1.00, a dry coil, which fixes no coil temperature. A unit's value is
    the median of its rows. Within a unit the rows give one value to the
    rounding of the ratio: its rows spread by 1.8 to 3.3 %, less than the 2.7 to
    4.9 % that half of the ratio's last printed digit leaves, and the value does
    not move with the outdoor temperature (a slope within 0.06 % per kelvin).
    Across the units it is not proportional to the nameplate: 337 to 444 W/K
    over 2.0 to 5.0 kW, where the default rule gives 308 to 769 W/K — 0.81 of
    the solved value for the smallest unit and 2.28 times it for the largest.

    The published capacities are net of the indoor fan's heat and are put on the
    coil's boundary with the model's rated indoor fan power (17 to 23 W), the
    catalogues printing none.

.. dropdown:: Cooling with the implied conductance

    With each unit's solved conductance in the wet coil the mean absolute
    difference between the model's and the published sensible heat ratio falls
    from 0.051 to 0.008. The COP bias goes from +1.6 % to −1.1 % and the mean
    absolute error from 10.4 % to 7.5 %: the mean and the rows both move towards
    the catalogue. By unit the bias runs from −10.9 % (2.0 kW) to +19.6 %
    (5.0 kW) with the default conductance and from −9.8 % to +10.6 % with the
    solved one, so the spread of the unit biases narrows from 30.5 to 20.5 points,
    by 33 %. The two smaller units stay 8 to 10 % low, and none of the
    conductances the study runs brings them to the catalogue: over a scan of 10
    conductances from half to a hundred times the default one, with every row at
    the conductance that gives it its highest COP, their bias is −7.2 % and
    −6.0 %. Giving the coil alone also re-solves the model's rated speed,
    from 52.3 to 64.7 rev/s for the 5.0 kW unit; the COP, the evaporating
    temperature and the pressure ratio of every row are the same as with the
    rated speed held (the efficiency maps take the speed in rev/s).

.. dropdown:: Where the rest of the bias lies

    With the solved conductance, 10 of the 180 rows lie outside the data of the
    efficiency maps (:doc:`/concepts/shared/compressor`): below their lowest
    pressure ratio at the evaporating temperature of the row, 5 of them on the
    cycle's pressure-ratio floor of 1.5; none is outside their speed range of 30
    to 110 rev/s. Their bias is +3.0 % against −1.4 % for the rows inside, and
    they add +0.2 points to the mean of −1.1 %. Along the pressure ratio the bias
    stays between +3.2 % and −2.3 % over five bands from the floor to above 2.3,
    highest on the floor, and along the evaporating temperature it is not
    ordered. It differs by unit, and within every unit it rises with the indoor
    condition: over all units from −6.0 % at 20 °C dry bulb / 14 °C wet bulb to
    +4.3 % at 32 °C / 24 °C, where the dry coil's rows stay between −9.4 % and
    −5.9 %. A least-squares fit on the unit and the indoor condition as
    categories accounts for 85 % of the variance of the rows' bias, and a linear
    fit on the pressure ratio, the speed and the evaporating temperature for
    70 %; these three move with the unit and the room, so the two figures are
    not shares of one total. At the model's own delivery and fan powers, its
    compressor draws 13 % more than the published COP leaves for it for the 2.0
    kW unit and 10 % less for the 5.0 kW unit. The study varies the indoor
    conductance only: the outdoor coil and fan and the compressor displacement,
    which these catalogues do not publish and the model sets by its default
    rules, are not varied, and nothing here says which of them the difference
    between the units comes from.

.. dropdown:: Heating with the implied conductance

    The indoor coil is the condenser in heating, and the heating
    grids publish no ratio to solve a conductance from. With the conductance of
    the cooling ratio the heating bias goes from +0.3 % to −3.2 % and the mean
    absolute error from 6.0 % to 7.5 %, and 7 rows of the two largest units fall
    short of the published capacity. By unit the bias runs from −3.1 % (2.0 kW)
    to +2.8 % (5.0 kW) with the default conductance, and from −0.9 % to −8.3 %
    with the solved one: closer for the two units whose conductance rises, from
    +1.3 % to −1.1 % for the 3.5 kW unit, and further for the two largest. Over
    the scan, with every row at its best conductance, the heating bias is +4.7 %,
    between +3.3 % and +5.6 % by unit.

.. dropdown:: Five candidate rules, and each as the default

    Five rules are fitted on four units and tested on the fifth: proportional to
    the nameplate, proportional to the airflow, a power of the airflow, one
    conductance for every size, and one heat per kelvin of driving difference.
    The last three give the left-out unit's ratio most closely, within 0.021,
    0.021 and 0.019 on average, where the default rule has 0.051 and a refitted
    nameplate rule 0.070; one conductance for every size is 389 W/K when fitted
    on all five. Each fit rests on four values. On the two Fujitsu units, shown
    but not scored, the rules do not reproduce the ratio: their tables imply 145
    and 226 W/K, the rules give 315 to 420 W/K, and the ratio is 0.12 off with
    any rule.

    Each rule, fitted on the five units, is run in place of the default on the
    two paths of the parity results, cooling and heating. With one conductance for
    every size the cooling rows go from +1.6 % to −0.7 % (mean absolute error 10.4 %
    to 8.3 %) and the heating rows from +0.3 % to −3.2 % (6.0 % to 7.1 %); over
    the two together the bias goes from +0.9 % to −1.9 % and the mean absolute
    error from 8.2 % to 7.7 %, with 359 of the 360 rows scored. The five rules end
    between −1.3 % and −2.2 %. With a dry indoor coil the same rule moves the
    cooling bias from −7.8 % to −12.6 %.

    On these five units every rule lowers both parity paths. Every rule raises the
    mean absolute error in heating; in cooling only the nameplate rule does not
    lower it. Over the two together the nameplate rule raises it, by 0.2 points,
    and the other four lower it, by 0.4 to 0.6 points. That is no test of the rules:
    they are fitted to the units they are scored on, and three of them leave 1 to 9
    heating rows of the two largest units short of the published capacity. No rule
    replaces the default.

    Over the scan, with every row at the conductance that gives it its highest
    COP, the cooling rows are at +4.0 %, from −7.2 % for the 2.0 kW unit to
    +21.2 % for the 5.0 kW unit, and the heating rows at +4.7 %, high for every
    unit: none of the conductances run brings the units together, and a rule that
    lowers the conductance of the two largest brings their cooling closer to the
    catalogue and takes their heating further from it. The figure is a bound over
    the conductances of the scan, not over every conductance. A row's COP is not
    always highest at the largest one (it is not on 7 of the 180 rows of a path at
    most), and from five times the default conductance up the bias at a single
    conductance is within 0.01 point of the figure.


Reproduce
=========

.. code-block:: bash

    PYTHONPATH=. uv run --extra integrations python -m validation.wet_coil_shr.simulate          # validation/results/wet_coil_shr_once/
    PYTHONPATH=. uv run --extra integrations python -m validation.indoor_ua_wet_coil.simulate    # validation/results/indoor_ua_wet_coil_once/

Neither study writes to the parity results. The parity results, the per-unit
files and ``summary.csv`` under ``validation/results/``, are the wet indoor
coil's: the column ``rh_room`` of a per-unit file records the room humidity of
each cooling row. The outdoor coil in heating is wet by default, and they carry
it.
