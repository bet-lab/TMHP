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
      - 10/15
      - 0.914
      - 6.43 → 5.59
      - 6.49
      - −3.98 → −1.70
      - 12.9 → 10.9
    * - WH-MXC12J9E8
      - 10/15
      - 1.033
      - 4.60 → 4.33
      - 4.52
      - +1.41 → +0.56
      - 9.5 → 8.6
    * - WH-MXC16J9E8
      - 7/15
      - 1.557
      - 12.68 → 4.23
      - 7.53
      - +12.68 → −1.79
      - 21.7 → 8.9
    * - WH-UQ09HE8
      - 15/15
      - 0.888
      - 3.88 → 3.45
      - 4.11
      - −2.88 → +0.04
      - 9.7 → 9.8
    * - WH-UQ12HE8
      - 14/15
      - 1.125
      - 4.57 → 3.84
      - 4.08
      - +1.76 → −1.24
      - 11.0 → 8.9
    * - WH-UQ16HE8
      - 16/18
      - 1.407
      - 9.45 → 6.49
      - 7.19
      - +8.74 → −1.21
      - 22.9 → 12.3
    * - WH-WXG09ME8
      - 15/15
      - 0.698
      - 9.46 → 7.67
      - 8.26
      - −5.65 → +2.87
      - 15.7 → 25.5
    * - WH-WXG12ME8
      - 15/15
      - 0.928
      - 4.25 → 3.79
      - 3.85
      - −2.08 → −0.25
      - 11.2 → 9.6
    * - WH-WXG16ME8
      - 12/15
      - 1.107
      - 5.03 → 3.82
      - 3.96
      - +4.92 → +2.33
      - 19.1 → 16.1
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 9/15
      - 0.969
      - 3.37 → 3.35
      - 4.39
      - −1.50 → −0.63
      - 9.8 → 9.0

The mean absolute error of the ten units falls from 6.37 to 4.66 % on average. It
rises for no unit, since it is the error the fit makes small. At rows held out,
each predicted with the factor fitted to all other rows of its table, it is
5.44 %. There it is larger than with the default maps on three units:
WH-MXC09J3E8, WH-UQ09HE8 and the Samsung unit. On WH-MXC16J9E8 it is 7.53 %,
against 4.23 % over the rows fitted: without one of four of its seven rows the fit
keeps a further row, A2/W55, and ends at 1.355 instead of 1.557.

One factor moves all rows of a unit in the same direction. Of the 123 rows
fitted, 76 end closer to the catalogue, by 4.4 percentage points on average, and
47 further off, by 3.2 on average and 12.6 at most. The rows more than 10 % off
fall from 27 to 8.

Of the 153 rows 30 are left out. The default maps give no result for 24 of them,
as in the parity tables. The other six have a result there and lose it at the
larger ``k_ov`` of their unit: the discharge gas is hotter and reaches
``T_dis_max``, so the model delivers less than the published capacity
(``capacity_short``) or does not run (``discharge_temp_above_max``). They are the
A−7/W45, A2/W55 and A2/W60 rows of WH-MXC16J9E8, the A−15/W55 row of WH-UQ12HE8
and the A−15/W50 and A−15/W55 rows of WH-UQ16HE8.

The ASHP (air-to-air) catalogues are not calibrated here: the harness has no
calibration adapter for them.


.. _validation-calibrated-method:

Check with the full cycle
=========================

The fit computes the COP at other values of ``k_ov`` from one full cycle per row
(:ref:`calibration-cop-curve`). ``validation/calibration/method.py`` checks this
without the short cut. It solves the rows of the same ten catalogues with the full
cycle at 16 values of ``k_ov`` from 0.5 to 2 and searches the ``k_ov`` with the
smallest error in these COPs, straight lines between them. The COPs computed from
the cycle at 1 differ from these by 0.35 % on average and 3.5 % at most. The fit
solves the cycle again at the ``k_ov`` it finds, so the search ends at the ``k_ov``
of the table above within 0.008 on every unit, and at its error within 0.01
percentage points.

The same search compares two errors a fit can make small: the mean absolute COP
error in % of the catalogue's COP (MAPE), which the fit uses, and the root mean
square of the COP difference (RMSE). It takes the rows fitted in the table above
and the values of ``k_ov`` at which each of them has a result. For WH-UQ16HE8 these
end at 1.4, where its RMSE still falls. The last column is the standard deviation
of ``k_ov`` when each row in turn is held out, in % of ``k_ov``.

.. list-table:: Fits to the COPs of the full cycle, means of the ten units
    :name: validation-calibrated-measures
    :header-rows: 1
    :widths: 25 25 25 25

    * - Error made small
      - MAPE, rows fitted [%]
      - MAPE, rows held out [%]
      - Spread of ``k_ov`` [%]
    * - MAPE
      - 4.66
      - 5.40
      - 3.2
    * - RMSE
      - 5.13
      - 5.43
      - 2.0

Both predict the rows held out equally well. The straight lines of a row end at
the last of the 16 values at which it has a result. For one row with the MAPE and
two with the RMSE this is below the ``k_ov`` of the others, and they do not count.
The fit uses the MAPE because it is the error these pages report, it counts a
deviation in % the same at a low and at a high COP, and it cannot end above that
of the default maps; with the RMSE it does on two of the ten units. Its drawback
is that ``k_ov`` depends more on single rows. The spread is largest, 12 %, for
WH-WXG09ME8: from 0.68 to 0.84 its MAPE changes by less than 0.25 percentage
points.

The COPs and the fits of every unit are in
``validation/results/calibration_method/``.


Citations
=========

- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
