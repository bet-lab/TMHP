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
      - 12/15
      - 0.907
      - 3.44 → 2.45
      - 2.51
      - −3.20 → −0.74
      - 10.4 → 7.0
    * - WH-MXC12J9E8
      - 10/15
      - 1.136
      - 4.37 → 2.45
      - 2.83
      - +4.37 → +0.99
      - 10.3 → 7.0
    * - WH-MXC16J9E8
      - 9/15
      - 1.340
      - 12.87 → 4.98
      - 5.68
      - +12.87 → +3.48
      - 20.1 → 12.6
    * - WH-UQ09HE8
      - 15/15
      - 0.963
      - 2.71 → 2.56
      - 2.85
      - −1.15 → −0.21
      - 9.8 → 8.7
    * - WH-UQ12HE8
      - 15/15
      - 1.156
      - 4.38 → 2.52
      - 2.55
      - +3.65 → +0.01
      - 8.1 → 5.3
    * - WH-UQ16HE8
      - 17/18
      - 1.333
      - 8.71 → 3.76
      - 4.12
      - +8.28 → −0.15
      - 20.2 → 9.6
    * - WH-WXG09ME8
      - 15/15
      - 0.690
      - 8.98 → 4.11
      - 5.20
      - −8.98 → +0.23
      - 14.3 → 11.2
    * - WH-WXG12ME8
      - 15/15
      - 0.905
      - 3.96 → 2.63
      - 2.68
      - −3.94 → −1.47
      - 11.6 → 9.6
    * - WH-WXG16ME8
      - 14/15
      - 1.058
      - 4.53 → 4.10
      - 4.78
      - +1.75 → +0.34
      - 12.9 → 11.1
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 10/15
      - 1.113
      - 4.95 → 4.16
      - 4.43
      - +3.79 → +0.95
      - 10.4 → 8.2

The mean absolute error of the ten units falls from 5.89 to 3.37 % on average. It
rises for no unit, since it is the error the fit makes small. At rows held out,
each predicted with the factor fitted to all other rows of its table, it is
3.76 %. There it is larger than with the default maps on two units:
WH-UQ09HE8 and WH-WXG16ME8.

One factor moves all rows of a unit in the same direction. Of the 132 rows
fitted, 96 end closer to the catalogue, by 4.1 percentage points on average, and
36 further off, by 2.0 on average and 9.2 at most. The rows more than 10 % off
fall from 25 to 3.

Of the 153 rows 21 are left out. The default maps give no result for 15 of them,
as in the parity tables. The other six have a result there and lose it at a
larger ``k_ov`` that the fit solves on its way: the discharge gas is hotter and reaches
``T_dis_max``, so the model delivers less than the published capacity
(``capacity_short``) or does not run (``discharge_temp_above_max``). They are the
A−15/W45 and A−7/W55 rows of WH-MXC12J9E8, the A−15/W45, A−7/W55 and A2/W60 rows
of WH-MXC16J9E8 and the A−15/W55 row of WH-UQ16HE8. A row once left out stays out,
also where the fit ends at a smaller ``k_ov`` at which it has a result again: the A−7/W55
row of WH-MXC12J9E8 and the A2/W60 row of WH-MXC16J9E8.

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
the cycle at 1 differ from these by 0.75 % on average and 5.5 % at most. The fit
solves the cycle again at the ``k_ov`` it finds, so the search ends at the ``k_ov``
of the table above within 0.066 on every unit, and at its error within 0.07
percentage points. The largest differences are those of WH-WXG09ME8 and
WH-WXG16ME8, whose error hardly changes between the two values.

The same search compares two errors a fit can make small: the mean absolute COP
error in % of the catalogue's COP (MAPE), which the fit uses, and the root mean
square of the COP difference (RMSE). It takes the rows fitted in the table above
and the values of ``k_ov`` at which each of them has a result. For Samsung EHS Mono
HT Quiet R32 14 kW these end at 1.1, where its MAPE still falls. The last column is the
standard deviation of ``k_ov`` when each row in turn is held out, in % of ``k_ov``.

.. list-table:: Fits to the COPs of the full cycle, means of the ten units
    :name: validation-calibrated-measures
    :header-rows: 1
    :widths: 25 25 25 25

    * - Error made small
      - MAPE, rows fitted [%]
      - MAPE, rows held out [%]
      - Spread of ``k_ov`` [%]
    * - MAPE
      - 3.36
      - 3.74
      - 1.5
    * - RMSE
      - 3.60
      - 3.87
      - 1.4

Both predict the rows held out almost equally well, and ``k_ov`` depends on single
rows about as much with either. The straight lines of a row end at
the last of the 16 values at which it has a result. For one row with the MAPE
this is below the ``k_ov`` of the others, and it does not count.
The fit uses the MAPE because it is the error these pages report, it counts a
deviation in % the same at a low and at a high COP, and it cannot end above that
of the default maps; with the RMSE it does on two of the ten units. With the MAPE the
spread is largest, 4.4 %, for WH-WXG09ME8: from 0.68 to 0.77 its MAPE changes by less
than 0.14 percentage points.

The COPs and the fits of every unit are in
``validation/results/calibration_method/``.


Citations
=========

- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
