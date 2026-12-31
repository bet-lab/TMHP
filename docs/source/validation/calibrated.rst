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
      - 12.5 → 12.2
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
      - 1.269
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
      - +4.78 → −0.30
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
rows of the same ten catalogues at 39 values and compares the three values the fit
starts from, and the error it makes small. It writes the COPs and both tables to
``validation/results/calibration_method/``.

Start values
------------

The three values are 1/S, 1 and S. The table gives the difference between the
curve and the full cycle at 15 values of ``k_ov`` from 0.59 to 1.70, in % of the
COP, and how many of the 145 rows the default maps solve get no curve.

.. list-table:: Difference between the curve and the full cycle [%], by the distance of the start values
    :name: validation-calibrated-start-values
    :header-rows: 1
    :widths: 12 22 22 22 22

    * - S
      - Mean
      - 99th percentile
      - Largest
      - Rows without a curve
    * - 1.05
      - 0.041
      - 0.69
      - 7.17
      - 0
    * - 1.10
      - 0.028
      - 0.54
      - 2.48
      - 1
    * - 1.20
      - 0.024
      - 0.45
      - 1.57
      - 0
    * - 1.35
      - 0.014
      - 0.26
      - 0.56
      - 0
    * - 1.40
      - 0.013
      - 0.20
      - 0.48
      - 2
    * - 1.50
      - 0.011
      - 0.13
      - 0.30
      - 3
    * - 2.00
      - 0.032
      - 0.27
      - 0.38
      - 8

The library uses S = 1.35. Of the 13 distances tried it is the widest that gives
every row a curve, and of those that do it has the smallest differences. With
values close together the small scatter of the solved COPs grows large in the
curve. With values far apart the model falls short of the published capacity of
more rows at the largest of them. The start values do not decide the result: the
fit solves every row again at the ``k_ov`` it finds.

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
      - −2.2 (−5.1 to −1.0)

At a given capacity the electric power is the capacity over the COP, so the
logarithm of the one ratio is minus that of the other, and both give the same
``k_ov``. The squared relative errors do not: on every unit that of the COP gives a
larger ``k_ov`` than the logarithm, and that of the power a smaller one. The squared
COP difference counts rows of high COP more and leaves the largest error.


Citations
=========

- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
