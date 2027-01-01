.. _validation-calibrated-parity:

=================
Calibrated parity
=================

:doc:`ashpb-parity` and :doc:`ashp-parity` run the default maps unchanged. To
model a particular machine, calibrate the maps to its catalogue
(:ref:`ashpb-compressor-calibration`). ``validation/calibration/run.py``
runs :func:`tmhp.calibrate_compressor`, which fits the one factor ``k_ov``, on
each scored ASHPB (air-to-water) catalogue with the model the parity harness
builds. It writes the records, a summary and the fixed figures of
:mod:`tmhp.compressor_plots` to ``validation/results/calibration/``.

.. list-table:: Relative COP error before and after the fit, over the rows fitted [%]
    :name: validation-calibrated-cop
    :header-rows: 1
    :widths: 24 9 9 15 11 17 15

    * - Unit
      - Rows fitted
      - ``k_ov``
      - Mean absolute
      - Mean absolute, held out
      - Mean
      - Largest
    * - WH-MXC09J3E8
      - 15/15
      - 0.819
      - 6.52 → 5.56
      - 6.17
      - −4.84 → −0.03
      - 12.5 → 12.3
    * - WH-MXC12J9E8
      - 15/15
      - 1.073
      - 5.24 → 5.21
      - 5.70
      - +1.70 → −0.10
      - 18.1 → 16.0
    * - WH-MXC16J9E8
      - 14/15
      - 1.468
      - 11.33 → 4.31
      - 4.49
      - +11.33 → +0.04
      - 21.5 → 8.3
    * - WH-UQ09HE8
      - 15/15
      - 0.909
      - 3.59 → 3.39
      - 3.67
      - −2.32 → +0.04
      - 8.9 → 9.5
    * - WH-UQ12HE8
      - 15/15
      - 1.064
      - 4.50 → 4.16
      - 4.23
      - +1.21 → −0.35
      - 11.0 → 9.1
    * - WH-UQ16HE8
      - 18/18
      - 1.270
      - 8.85 → 7.60
      - 7.73
      - +6.03 → −0.57
      - 21.9 → 13.9
    * - WH-WXG09ME8
      - 15/15
      - 0.825
      - 8.89 → 7.57
      - 7.88
      - −4.84 → −0.15
      - 15.9 → 21.6
    * - WH-WXG12ME8
      - 15/15
      - 0.939
      - 3.99 → 3.67
      - 3.62
      - −1.71 → −0.19
      - 10.9 → 9.6
    * - WH-WXG16ME8
      - 12/15
      - 1.220
      - 4.94 → 4.34
      - 4.98
      - +4.78 → −0.31
      - 19.2 → 13.2
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 10/15
      - 0.937
      - 3.04 → 3.21
      - 3.54
      - −1.77 → −0.04
      - 10.2 → 8.4

The mean absolute error of the ten units falls from 6.09 to 4.90 % on average. At
rows held out of the fit, each predicted with the factor fitted to the other
four fifths of its table, it is 5.20 %. The fit makes the squared error small, not
the mean absolute one: for the Samsung unit the mean absolute error rises, from
3.04 to 3.21 %.

One factor moves all rows of a unit in the same direction. Of the 144 rows
fitted, 84 end closer to the catalogue, by 4.1 percentage points on average, and
60 further off, by 2.8 on average and 6.9 at most. The rows more than 10 % off
fall from 32 to 13.

Nine of the 153 rows are left out. Eight have no result on the default maps, as
in the parity tables: their published capacity is above the ceiling of the model.
The ninth is the A−15/W60 row of WH-MXC16J9E8, which the default maps solve and
the calibrated ones do not: at ``k_ov`` 1.50, the first value fitted, the model
falls short of its capacity (``capacity_short``).

The ASHP (air-to-air) catalogues are not calibrated here: the harness has no
calibration adapter for them.


.. _validation-calibrated-method:

Choices behind the fit
======================

The fit solves every row with the full cycle at three values of ``k_ov`` and reads
the COP at any other value from the curve through them
(:ref:`calibration-cop-curve`). ``validation/calibration/method.py`` solves the
rows of the same ten catalogues at 37 values of ``k_ov``, repeats the fits from
other start values, and compares the errors a fit can make small. It writes the
COPs, the fits and both tables to ``validation/results/calibration_method/``.

Start values
------------

The fit starts from 0.7, 1 and 1.3. The table repeats the ten fits from other
values: the rows fitted, and the largest change of a unit's ``k_ov`` from the one
the library finds. The last two columns are the difference between the curve
through the three start values and the full cycle, in % of the COP, at 15 values
of ``k_ov`` from 0.59 to 1.70.

.. list-table:: The fit from other start values
    :name: validation-calibrated-start-values
    :header-rows: 1
    :widths: 22 15 25 19 19

    * - Start values
      - Rows fitted
      - Largest change of ``k_ov`` [%]
      - Curve, mean [%]
      - Curve, largest [%]
    * - 0.9, 1, 1.1
      - 144
      - 0.04
      - 0.028
      - 2.33
    * - 0.8, 1, 1.2
      - 144
      - 0.02
      - 0.022
      - 1.19
    * - 0.7, 1, 1.3
      - 144
      - --
      - 0.015
      - 0.65
    * - 0.65, 1, 1.35
      - 144
      - 0.02
      - 0.014
      - 0.55
    * - 0.6, 1, 1.4
      - 143
      - 1.42
      - 0.014
      - 0.48
    * - 0.5, 1, 1.5
      - 142
      - 4.15
      - 0.018
      - 0.33

The start values do not decide the result. The fit solves every row again at the
``k_ov`` it finds, and for steps up to 0.35 either side of 1 it ends within 0.07 %
of the same one. From 1.4 on the model falls short of the capacity of the A−15/W60
row of WH-MXC09J3E8, and from 1.45 on also of that of WH-MXC12J9E8: the row drops
out of the fit, and ``k_ov`` changes with the rows.

Measure of the error
--------------------

The fit makes the sum of squared ``ln(COP_model / COP_catalogue)`` small. The table
gives the mean absolute COP error with other measures, as means of the ten units:
at the rows fitted and at rows held out (ten random splits into five parts). The
last column is the change of ``k_ov`` from the value the logarithm gives.

.. list-table:: The fit with other measures of the error
    :name: validation-calibrated-measures
    :header-rows: 1
    :widths: 36 14 14 36

    * - Measure made small
      - Rows fitted [%]
      - Rows held out [%]
      - Change of ``k_ov``, mean (range) [%]
    * - ln(COP ratio), squared
      - 4.94
      - 5.39
      - --
    * - Relative COP error, squared
      - 4.94
      - 5.39
      - +2.3 (+1.0 to +5.6)
    * - Relative COP error, absolute
      - 4.81
      - 5.55
      - −0.1 (−10.2 to +6.0)
    * - COP difference, squared
      - 5.31
      - 5.72
      - +9.6 (+0.9 to +24.6)
    * - Relative power error, squared
      - 4.97
      - 5.42
      - −2.2 (−5.2 to −1.0)

A model COP of twice the catalogue's has a relative error of +100 %, one of half
the catalogue's −50 %. For the electric power it is the other way round, since at a
given capacity the power is the capacity over the COP. The logarithm gives both the
same size, +0.69 and −0.69, for the COP and for the power, so both give the same
``k_ov``. The squared relative errors do not: on every unit that of the COP gives a
larger ``k_ov`` than the logarithm, and that of the power a smaller one. A fit to
relative errors favours predictions that are too low, and one to the logarithm of
the ratio does not (`Tofallis, 2015 <https://doi.org/10.1057/jors.2014.103>`_). The
squared COP difference counts rows of high COP more and leaves the largest error.


Citations
=========

- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
