===========
ASHP parity
===========

See how the ASHP (air-to-air) units compare with their catalogues in cooling
and heating: where the bias lies, what the offset is made of, the capacity
the model reaches, and what the wet indoor coil and its conductance change.
Every result on this page uses the default compressor maps unchanged. Read
each one with the properties of those maps in
:ref:`validation-reading-the-residuals`, which also gives the group figures
of both families.

**Every ASHP point is evaluated**: the 360 Daikin points are scored, and the
244 Fujitsu points are shown but not scored.

No ASHP unit has a scroll without injection, the compressor the maps
describe: the Fujitsu units publish a rotary compressor; their bias is
+14.1 % (all 244). The Daikin units
publish a swing compressor.

The biases are stated here, not corrected. The figures in the rest of this
paragraph are those of the five Daikin units; the Fujitsu units run high in
both modes (:ref:`group figures <validation-group-headlines>`). **Daikin cooling runs low at
every outdoor temperature**, from −16.3 % at 20 °C to −14.5 % at 40 °C
outdoor. The dry indoor coil (see `Cooling and latent load`_) does not make it
optimistic: the cooling rows with the least latent load (sensible heat ratio
0.95 or above, 25 rows) run −20.0 %, and those with the most latent load
(below 0.75, 79 rows) −10.7 %. It is part of what holds cooling low: run with
the room humidity of each row, the wet coil is at −5.4 % over the same rows,
+5.0 % on the wettest and −18.3 % on the driest (② below). At
the rating point the three smallest Daikin units, with the highest nameplate
EER, sit 14 to 20 % low (①). **Daikin heating runs low at every outdoor
temperature but the coldest**, the frost-free ones included: with the frost
and defrost adjustment (the EnergyPlus DX heating-coil model, its constants
unchanged; :ref:`ASHP frost and defrost <ashp-frost>`) the bias is −12.7 % at 0 °C, −13.4 % at
−5 °C, −10.0 % at −10 °C and +1.9 % at −15 °C outdoor, against −6.2 % and
−6.5 % at 6 and 10 °C, where the coil does not frost. Without the adjustment
the same rows run +8.4 %, +4.0 %, +5.0 % and +15.6 %. The outdoor coil
is wet (:ref:`ashp-wet-outdoor-coil`), and the
harness gives no outdoor humidity, so every row is run at the default relative
humidity of 0.84. The adjustment is
evaluated at the evaporating temperature of each operating point
(:ref:`the coil temperature <ashp-frost-coil>`), which follows the
load on the coil; these catalogues are rated at or near full load, so what
the load changes shows in the part-load trajectory of :doc:`part-load` and
:doc:`compressor-maps`.

The Fujitsu offset is large in heating, where 88 of the 100 Fujitsu heating
points run high. The box below separates its causes.

.. _validation-ashp-offset:

.. admonition:: The offset is three things, not one
    :class: important

    Hardware efficiency is one of three causes of the gap. Comparing each
    machine at its own **nominal**
    rating point -- no forced maximum output, the cleanest comparison
    available -- separates them. The cooling rating rows are not free of
    latent load (sensible heat ratio 0.66 for the Fujitsu units, 0.69 to 1.00
    for the five Daikin units); that is the second cause below.

    **① Residual hardware efficiency (about 20 points at the heating rating
    point).** At the nominal heating rating point Daikin lands between −7 and
    −2 % and Fujitsu at +16 to +17 %; at the cooling rating point Daikin spans
    −20 to −3 %, falling with nameplate EER, and Fujitsu +10 to +18 %. That part is real and it is
    the defaults' responsibility: the two product lines are built to different
    efficiency targets and a rule written per kilowatt cannot tell which one
    it is looking at.

    **② Dehumidification, cooling half.** The results on this page are those
    of the dry indoor coil, which carries the whole published capacity as
    sensible heat. At its rating point the Fujitsu removes 34 % of its duty as
    latent heat (SHR 0.66) against 2 % for the Daikin RXM25A (SHR 0.98; the
    five Daikin units go from 1.00 for the 2.0 kW unit to 0.69 for the 5.0 kW
    one). Within the Daikin set alone, the bias of the 180 cooling points
    correlates with their
    sensible heat ratio at *r* = −0.76: the more latent load, the higher the
    model's COP against the catalogue's. The dry coil is not what raises it.
    To move the same total heat it has to run colder than a coil that also
    condenses water, which costs lift and COP; run with the wet coil, the
    Daikin rows are higher in every band, the wettest most, and the
    correlation is stronger (`Cooling and latent load`_). The Fujitsu rows,
    shown but not scored and run the same way at the indoor wet bulb their
    tables print, go the same direction: from −1.7 % to +2.0 % and from
    +6.8 % to +12.8 %.

    **③ Maximum-capacity tables, heating half.** Fujitsu's heating grid is
    published at maximum capacity, with the compressor pinned at full speed
    where its efficiency is worst. The harness asks for that same duty and the
    model meets it well below its speed ceiling (median 72 and 75 rev/s of
    120). Because the two operating points differ, the comparison flatters
    the model.

    Only ① is a property of the defaults. ② is a stated model boundary and ③ is
    a property of the source document.

.. admonition:: Where each machine sits in the measured band
    :class: note

    Backing the conductance out of each machine's own rating point — "if the
    whole residual were conductance, how much would it be?" — places each one
    against a population of coils. The population is 1,414 component coils
    rated under EN 328 and ENV 327, and the implied conductance is written as
    a ``Q/x`` rule per watt of nameplate; the default itself is a
    rating-point LMTD, ``UA = hp_capacity / LMTD``, and its 5.0 K for the
    outdoor coil as a condenser is the rule ``Q/5.0`` (:doc:`defaults`). The
    back-out is regenerated with the model.

    .. list-table::
        :header-rows: 1
        :widths: 34 22 22 22

        * - Unit
          - Nameplate EER
          - Implied rule
          - In the band?
        * - FTXM20A / RXM20A
          - 5.41
          - none in Q/2–Q/16
          - **outside** (high end)
        * - FTXM25A / RXM25A
          - 5.21
          - none in Q/2–Q/16
          - **outside** (high end)
        * - FTXM35A / RXM35A
          - 4.61
          - none in Q/2–Q/16
          - **outside** (high end)
        * - FTXM42A / RXM42A
          - 4.20
          - Q/2.7
          - **outside** (high end)
        * - FTXM50A / RXM50A
          - 3.68
          - Q/4.5
          - inside
        * - ASUH09LPAS
          - 3.67
          - Q/6.6
          - inside
        * - ASUH12LPAS
          - 3.23
          - Q/7.6
          - **outside** (low end)

    The band is **Q/3.3 to Q/7.1** at p10–p90 of 1,414 component coils, on the
    nameplate-capacity basis.
    Four of the five Daikin units lie beyond its high end: no conductance
    in Q/2–Q/16 closes the cooling gap of the three smallest, and the FTXM42A
    needs Q/2.7. Only the FTXM50A is inside (Q/4.5). Of the Fujitsu pair, the
    ASUH09LPAS is inside (Q/6.6) and the ASUH12LPAS behaves like a machine with
    less coil conductance per kilowatt than 90 % of the population (Q/7.6
    against Q/7.08). A default near the median of the band (``Q/5.0``)
    under-predicts the most efficient machines and over-predicts the
    Fujitsu pair, which is the residual pattern above.

    .. note::

        The band must be quoted on the same basis as the rule. Component
        catalogues report conductance per unit of *coil* duty; the rule is
        written against the *nameplate*, and the two differ by ``1 + 1/EER``
        = 1.307. Carrying the median across without the band makes a default
        look better placed in its population than it is.

.. figure:: ../_static/validation_residuals.svg
    :name: validation-residual-figure
    :alt: Three panels: the conductance back-out per machine, those machines
        placed against the 1,414-coil measured band, and model bias at each
        machine's rating point sorted by nameplate EER.
    :align: center
    :width: 100%

    Reproduce with ``uv run python -m validation.analysis.residual_decomposition``
    and ``uv run python -m scripts.validation.residual_figure``.

.. admonition:: Why the default is not moved
    :class: note

    Moving the default conductance would improve the numbers on this page for
    the machines at one end of the band at the cost of the other. The
    rating-point LMTD defaults are the earlier approach-temperature
    conductances, fixed from an archive of machine data and a hold-out rule
    before the parity results were read, rounded to 0.5 K; they were not
    tuned to these results (:doc:`defaults`). Changing them afterwards to
    improve a parity plot is calibration wearing validation's clothes — the
    exact thing this harness is built to prevent. The spread is reported
    instead. To follow a particular machine, pass its own rating-point LMTDs
    (:doc:`defaults`).

Two smaller patterns:

**The ASHPB (air-to-water) set rests mostly on published displacements; the
ASHP set does not.** The nine Panasonic ASHPB units publish compressor
displacement; the Samsung ASHPB unit and every ASHP unit run on the library's
default displacement. Neither Daikin nor Fujitsu prints a displacement, and a
search of five data books, three service manuals and two specification sheets
found none for any of their units. So the ASHP panel is also a test of the
library's *default* displacement rather than of a specification input.

**Both ASHP refrigerants are present for a reason.** Daikin's
pair-application range is entirely R-32. Without the Fujitsu R-410A units that
panel would say nothing about whether the physics carries across working
fluids. In the ASHP set, though, refrigerant goes with manufacturer and rating
standard: all 360 R-32 points are Daikin's, rated to EN 14511, and all 244
R-410A points are Fujitsu's, rated to AHRI 210/240. The ASHP panel therefore
cannot separate a refrigerant effect in the offset above from the other two.
In the ASHPB set the three R-410A units sit at 3.9 to 8.9 % MAPE and the
seven R-32 and R-290 units at 3.1 to 12.7 % (:doc:`ashpb-parity`).

.. note::

    The ASHP COP on this page is the heat delivered to the indoor air,
    with fan heat counted once (:ref:`ASHP fan control <ashp-fan-control>`),
    over the system input; it is not the coil duty over the input
    (``Q_ref_iu / E_tot``).


Capacity
========

The capacity ratio is the duty the model delivers at the catalogue request
divided by the published duty. The capacity score includes short points.
A point that falls more than 1 % short contributes to the capacity score and
is excluded from the COP score.
Capacity scores are grouped by catalogue status and model class. The group
shown but not scored is diagnostic. In ``summary.csv``, the ``class_``
columns describe the model class and status of the catalogue on that row. In
``manifest.json``, ``capacity_by_status_and_model_class`` uses the status
keys ``adopted`` (scored) and ``hold`` (shown but not scored) for the groups
present in the results.

.. list-table::
    :header-rows: 1

    * - Model class
      - Scope
      - Short points
      - Mean ratio
      - Minimum ratio
      - Ceilings (mean headroom)
      - Lower bounds
      - No estimate
    * - ASHP
      - Scored
      - 0 / 360
      - 100.00 %
      - 100.00 %
      - 360 (166.07 %)
      - 0
      - 0
    * - ASHP
      - Shown but not scored
      - 0 / 244
      - 100.00 %
      - 100.00 %
      - 244 (166.71 %)
      - 0
      - 0

Probe headroom is the probed duty divided by
the published duty. For ASHP, the probe uses
:meth:`~tmhp.air_source_heat_pump.AirSourceHeatPump.max_capacity`.
If the probe returns a lower duty than the ordinary solve within the relative
validation tolerance of 10⁻⁶, the probe records the duty from the ordinary
solve. A larger drop
or a failed probe leaves the estimate missing.

All 360 scored ASHP points ran without discharge control (12.1 % MAPE
and −11.5 % bias).
Scored points with a missing control flag, or with control active and
missing suction quality, are counted in the ``unknown`` stratum.


Cooling and latent load
=======================

The parity results on this page are those of the dry indoor coil: the model
carries the whole published cooling capacity as sensible heat. Manufacturer
cooling grids publish total capacity, part of which is dehumidification, and
each cooling point in the catalogue files records its sensible heat ratio for
this reason, and its indoor wet bulb with it. The catalogues print the
sensible and the total capacity; the ratio in the files is their quotient,
rounded to two decimals. Heating points have no latent component.

``AirSourceHeatPump`` can also be given the room humidity, and its indoor coil
then condenses water below the room's dew point (:ref:`ashp-wet-coil`). A
one-off study runs the 180 Daikin cooling points both ways — dry, and wet at
the indoor dry bulb and wet bulb each row is published at
(``validation/wet_coil_shr/simulate.py``, results in
``validation/results/wet_coil_shr_once/``). Its dry pass is the parity
result above, row for row. The model's sensible heat ratio is taken net of
the indoor fan's heat, as the published capacities are. The two Fujitsu
units, shown but not scored, are run the same way and reported apart, at the
end of this section.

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
      - −10.7 %
      - +5.0 %
    * - 0.75 to 0.95
      - 76
      - 0.85
      - 0.84
      - −18.4 %
      - −12.1 %
    * - 0.95 and above
      - 25
      - 0.98
      - 0.94
      - −20.0 %
      - −18.3 %
    * - all
      - 180
      - 0.79
      - 0.81
      - −15.3 %
      - −5.4 %

**Sensible heat ratio.** The wet coil gives 0.81 against the published 0.79 on
average, with a mean absolute difference of 0.048 and a correlation of
*r* = 0.95 over the 180 rows; single rows differ by −0.13 to +0.09. It moves
less with the size of the unit than the catalogue does: 0.04 low for the
2.0 kW unit (0.90 against 0.94), 0.08 high for the 5.0 kW unit (0.73 against
0.66). Put as a temperature: over the 172 rows that publish a ratio below 1,
the model's evaporating temperature is on average 1.0 K above the coil
temperature at which its own coil line gives the published ratio (−1.6 to
+3.6 K by row; 0.4 K below it for the 2.0 kW unit, 3.0 K above for the 5.0 kW
unit). The band at 0.95 and above is not a dry band: 17 of its 25 rows publish
a ratio below 1, and the model's coil condenses water on 24 of them.

**COP.** Over these rows the wet coil runs its evaporator 3.3 K warmer than
the dry one for the same total heat and draws 9.8 % less — less on 179 of the
180 rows, which is what these conditions give and not a property of a wet coil
(:ref:`ashp-wet-coil`). The bias goes from −15.3 % to −5.4 % and the mean
absolute error from 15.3 % to 10.7 %. The gain is not even. It grows with the
latent load — 15.8 points where the published ratio is below 0.75, 1.7 points
at 0.95 and above — so the wet coil passes the catalogue at one end and stays
low at the other: +5.0 % where the published ratio is below 0.75, −18.3 % at
0.95 and above, and the correlation of the bias with the ratio goes from
*r* = −0.76 to −0.93. By unit the dry coil runs from −20.2 % (2.0 kW) to
−6.7 % (5.0 kW) and the wet coil from −16.6 % to +10.9 %: closer to the
catalogue for four units, further from it for the largest. The dry coil
therefore holds the cooling results of this page low, by 9.8 points on
average, and it is not the whole of their low bias: the rows with the least
latent load run 18 to 20 % low with either coil. The study does not say where
that comes from, nor why the wettest rows pass the catalogue: the indoor
coil's default conductance (the nameplate over a rating-point LMTD of 6.5 K,
a fixed ratio to the capacity not derived for a wet coil), the outdoor coil,
the compressor level and the airflow all enter.
The size trend at
least is the indoor coil's default: a conductance solved from each row's
published ratio is nearly constant within a unit (1.8–3.3 % scatter over its
rows) and runs from 382 W/K (2.0 kW) to 337 W/K (5.0 kW), where the default
gives 308 to 769 W/K; with it the spread of the unit biases goes from 27.5 to
16.9 points. As a
sensitivity,
not a calibration (the coil given as a rating-point LMTD of 13 K and of
3.25 K): with the indoor coil's rated conductance halved the wet-coil bias is
−12.0 % and the ratio 0.70 (0.09 low); doubled, −3.2 % and 0.86 (0.07 high).
A smaller coil runs colder, which lowers the ratio and the COP together: the
three values show that trade-off, and none of them is a best one.

**The capacity the comparison runs at.** The harness passes the published
capacity as the request, which the model takes as the heat of the coil, before
the indoor fan's heat; the published capacity is the net one. Over the wet
rows the room therefore receives 20.5 W (0.63 %) less than published on
average, and more than 1 % less on 1 row. With the request raised until the
net delivery is the published capacity (20.5 W more on average) the COP is
0.21 % lower: the bias is −15.6 % dry and −5.6 % wet, on all 180 rows, and
nothing above turns on the difference. The coil temperature a published ratio
implies is computed with that ratio taken as the coil's own; putting the
ratio on the coil's boundary with the model's fan heat raises it by 0.04 K on
average.

**The Fujitsu units.** The manual prints the indoor condition of its
cooling tables as six dry bulb / wet bulb pairs, so the 144 cooling rows of
the two units are run wet as well. They are shown but not scored (AHRI
210/240; the manual states neither what its input power includes nor whether
its capacities are net of the indoor fan's heat), and nothing of theirs
enters a figure above.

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
      - 0.77
      - −1.7 %
      - +2.0 %
    * - ASUH12LPAS
      - 72
      - 0.69
      - 0.75
      - +6.8 %
      - +12.8 %

The wet coil raises these as well, from a dry-coil bias near zero for the
ASUH09LPAS and above it for the ASUH12LPAS: here it moves the model away from
the catalogue (mean absolute error 14.8 % dry, 18.6 % wet). The model does
not reproduce the published ratio.
The published ratio lies between 0.58 and 0.74 on 138 of the 144 rows and
hardly follows the room state; the model's ratio follows it. The two
correlate weakly (*r* = 0.32, mean absolute difference 0.131). On 18 rows
the published ratio is one that a straight coil line cannot give at the
row's room state: on 10 it lies below the line's lowest ratio, and on 8
inside the step the line takes at the triple point, below which the water
leaves as frost with the latent heat of sublimation.

The wet indoor coil is an option of the model, not the basis of this page:
every other figure here, and the parity results (the per-unit files and
``summary.csv`` under ``validation/results/``), are the dry indoor coil's.
(The outdoor coil in heating is wet by default, and the parity results carry
it.) The
wet-coil study keeps its own results in
``validation/results/wet_coil_shr_once/``.


Indoor coil conductance
=======================

The indoor coil's rated conductance defaults to the nameplate over a
rating-point LMTD of 6.5 K (``LMTD_iu_rated``; ``RATED_LMTD_DEFAULTS_K``),
0.154 W/K per watt of nameplate: a fixed ratio to the capacity, chosen because
the indoor-coil data do not agree on an approach law (:doc:`defaults`), and not
derived for a wet coil. A one-off study reads that conductance from the
catalogues instead
(``validation/indoor_ua_wet_coil/simulate.py``, results in
``validation/results/indoor_ua_wet_coil_once/``). The model's wet coil has one
surface temperature, the evaporating temperature, and its sensible heat ratio
depends on the room state and that temperature alone. A cooling row's
published total capacity, sensible heat ratio, indoor dry bulb and wet bulb
therefore fix the coil temperature at which the model prints that ratio, and
with the published indoor airflow the conductance that carries the row's heat
there. No compressor enters that step. The published capacities are net of the
indoor fan's heat and are put on the coil's boundary with the model's rated
indoor fan power (17 to 23 W), the catalogues printing none. The study then
runs the 180 Daikin cooling rows with the wet coil and the 180 heating rows
with that conductance, tests five candidate rules for it, and runs each rule
as the default. Each conductance it runs is given to the model as the
rating-point LMTD it implies, ``hp_capacity / UA``. It changes no default; the
two Fujitsu units, shown but not scored, are an out-of-family check of the
ratio only.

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

**The conductance.** 172 of the 180 rows publish a ratio below 1 and are
solved; the other 8 publish 1.00, a dry coil, which fixes no coil temperature.
A unit's value is the median of its rows. Within a unit the rows give one
value to the rounding of the ratio: its rows spread by 1.8 to 3.3 %, less than
the 2.7 to 4.9 % that half of the ratio's last printed digit leaves, and the
value does not move with the outdoor temperature (a slope within 0.06 % per
kelvin). Across the units it is not proportional to the nameplate: 337 to
444 W/K over 2.0 to 5.0 kW, where the default rule gives 308 to 769 W/K —
0.81 of the solved value for the smallest unit and 2.28 times it for the
largest.

**Cooling with that conductance.** With each unit's solved conductance in the
wet coil the mean absolute difference between the model's and the published
sensible heat ratio falls from 0.048 to 0.005. The COP bias goes from −5.4 % to
−8.3 % and the mean absolute error from 10.7 % to 9.7 %: the mean moves away
from the catalogue, the rows towards it. By unit the bias runs from −16.6 %
(2.0 kW) to +10.9 % (5.0 kW) with the default conductance and from −15.5 % to
+1.4 % with the solved one, so the spread of the unit biases narrows from
27.5 to 16.9 points, by 39 %. The two smaller units stay 14 to 15 % low, and
none of the conductances the study runs brings them to the catalogue: over a
scan of 10 conductances from half to a hundred times the default one, with
every row at the conductance that gives it its highest COP, their bias is
−12.4 % and −11.5 %. Giving the coil alone also re-solves the model's rated
speed, from 51.9 to 64.4 rev/s for the 5.0 kW unit; the COP, the evaporating
temperature and the pressure ratio of every row are the same as with the
rated speed held (the efficiency map takes the speed in rev/s).

**Where the rest lies.** With the solved conductance, 12 of the 180 rows lie
outside the data of the efficiency map
(:doc:`/concepts/shared/compressor`): below its lowest
pressure ratio at their evaporating temperature, 6 of them on the cycle's
pressure-ratio floor of 1.5; none is outside its speed range of 30 to
110 rev/s. Their bias is −6.2 % against −8.5 % for the rows inside, and they
carry 0.4 of the 8.3 points. Along the pressure ratio the bias stays between
−5.0 % and −9.1 % over five bands from the floor to above 2.3, and along the
evaporating temperature it is not ordered. It differs by unit, and within
every unit it rises with the indoor condition: over all units from −13.4 % at
20 °C dry bulb / 14 °C wet bulb to −2.2 % at 32 °C / 24 °C, where the dry
coil's rows stay between −17.1 % and −13.4 %. A least-squares fit on the unit
and the indoor condition as categories accounts for 93 % of the variance of
the rows' bias, and a linear fit on the three axes of the map for 63 %; the
axes move with the unit and the room, so the two figures are not shares of
one total. At the model's own delivery and fan powers, its compressor draws
22 % more than the published COP leaves for it for the 2.0 kW unit and 1 %
less for the 5.0 kW unit. The study varies the indoor conductance only: the
outdoor coil and fan and the compressor displacement, which these catalogues
do not publish and the model sets by its default rules, are not varied, and
nothing here says which of them the difference between the units comes from.

**Heating.** The indoor coil is the condenser in heating, and the heating
grids publish no ratio to solve a conductance from. With the conductance of
the cooling ratio the heating bias goes from −7.8 % to −10.9 %, and 7 rows of
the two largest units fall short of the published capacity. By unit it runs
from −11.1 % (2.0 kW) to −5.2 % (5.0 kW) with the default conductance, and
from −9.2 % to −15.1 % with the solved one: closer for the two units whose
conductance rises, further for the three whose conductance falls. Over the
scan, with every row at its best conductance, the heating bias is −4.0 %,
between −5.6 % and −2.9 % by unit.

**Candidate rules.** Five rules are fitted on four units and tested on the
fifth: proportional to the nameplate, proportional to the airflow, a power of
the airflow, one conductance for every size, and one heat per kelvin of
driving difference. The last two give the left-out unit's ratio most closely,
within 0.018 and 0.019 on average, where the default rule has 0.048 and a
refitted nameplate rule 0.070; one conductance for every size is 389 W/K when
fitted on all five. Each fit rests on four values. On the two Fujitsu units,
shown but not scored, the rules do not reproduce the ratio: their tables imply 145 and
226 W/K, the rules give 315 to 420 W/K, and the ratio is 0.11 to 0.12 off with
any rule.

**As the default.** Each rule, fitted on the five units, is run in place of
the default on the two paths of the parity results above. With one conductance
for every size the cooling rows with the dry coil go from −15.3 % to −20.0 %
and the heating rows from −7.8 % to −10.8 %; over the two together the bias
goes from −11.5 % to −15.4 % and the mean absolute error from 12.1 % to
15.8 %, with 358 of the 360 rows scored. The five rules end between
−14.7 % and −15.9 %. On the wet cooling path the same rule moves the bias from
−5.4 % to −7.9 % (mean absolute error 10.7 % to 10.1 %). No rule replaces the
default. On these five units every rule lowers both parity paths.
Over the scan, with every row at the conductance that gives it its highest
COP, the dry-coil cooling rows are still −9.7 % and the heating rows −4.0 %,
low for every unit: none of the conductances run brings those results to the
catalogue, and a rule that lowers the conductance of the larger units moves
them further from it. That figure is a bound over the conductances of the
scan, not over every conductance. A row's COP is not always highest at the
largest one (it is not on 9 of the 180 rows of a path at most), and from
five times the default conductance up the bias at a single conductance is
within 0.01 point of the figure.

**Limits.** One family of five wall-mounted units of one manufacturer. The
ratio is published to two decimals. One value per unit to that rounding is
also what a table computed with a fixed bypass factor would give; the study
cannot tell that from a measured one. The fan heat is the model's rated fan
power, not a published one, and on 13 of the 180 rows the model runs its
indoor fan below the published airflow. The coil of the model has one surface
temperature, equal to the evaporating temperature, and the tables print no
refrigerant temperature to test that with. The heating tables print nothing
to solve a heating conductance from.


Citations
=========

- Daikin, *RXM-A engineering data book*, EEDEN24-200.

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
