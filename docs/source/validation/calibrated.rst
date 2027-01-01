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
      - 0.855
      - 6.70 → 5.59
      - 7.49
      - −5.06 → −1.28
      - 12.9 → 11.0
    * - WH-MXC12J9E8
      - 15/15
      - 1.036
      - 5.26 → 5.00
      - 5.04
      - +2.00 → +1.10
      - 18.3 → 17.2
    * - WH-MXC16J9E8
      - 13/15
      - 1.558
      - 12.18 → 4.15
      - 4.77
      - +12.18 → −1.13
      - 21.8 → 8.9
    * - WH-UQ09HE8
      - 15/15
      - 0.888
      - 3.86 → 3.44
      - 4.11
      - −2.86 → +0.05
      - 9.7 → 9.8
    * - WH-UQ12HE8
      - 15/15
      - 1.125
      - 4.52 → 4.01
      - 4.78
      - +1.40 → −1.57
      - 11.1 → 8.9
    * - WH-UQ16HE8
      - 18/18
      - 1.345
      - 8.89 → 7.07
      - 7.58
      - +7.28 → −1.12
      - 22.9 → 13.1
    * - WH-WXG09ME8
      - 15/15
      - 0.715
      - 9.37 → 7.68
      - 8.50
      - −5.50 → +2.41
      - 15.7 → 25.1
    * - WH-WXG12ME8
      - 15/15
      - 0.929
      - 4.13 → 3.71
      - 3.72
      - −1.93 → −0.15
      - 11.0 → 9.5
    * - WH-WXG16ME8
      - 12/15
      - 1.107
      - 5.06 → 3.81
      - 3.98
      - +4.94 → +2.37
      - 19.2 → 16.2
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 10/15
      - 1.018
      - 3.07 → 3.05
      - 3.80
      - −1.31 → −1.80
      - 9.8 → 10.4

The mean absolute error of the ten units falls from 6.30 to 4.75 % on average. It
rises for no unit, since it is the error the fit makes small. At rows held out,
each predicted with the factor fitted to all other rows of its table, it is
5.38 %. There it is larger than with the default maps on four units: WH-MXC09J3E8,
WH-UQ09HE8, WH-UQ12HE8 and the Samsung unit.

One factor moves all rows of a unit in the same direction. Of the 143 rows
fitted, 90 end closer to the catalogue, by 4.3 percentage points on average, and
53 further off, by 3.2 on average and 11.8 at most. The rows more than 10 % off
fall from 33 to 12.

Ten of the 153 rows are left out. Eight have no result on the default maps, as
in the parity tables: their published capacity is above the ceiling of the model.
The other two are the A−15/W55 and A−15/W60 rows of WH-MXC16J9E8, which the
default maps solve: at ``k_ov`` 1.558, the first value fitted, the model falls
short of their capacity (``capacity_short``).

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
the cycle at 1 differ from these by 0.4 % on average and 3.5 % at most. The fit
solves the cycle again at the ``k_ov`` it finds, so the search ends at the ``k_ov``
of the table above within 0.002 on every unit.

The same search compares two errors a fit can make small: the mean absolute COP
error in % of the catalogue's COP (MAPE), which the fit uses, and the root mean
square of the COP difference (RMSE). The last column is the standard deviation of
``k_ov`` when each row in turn is left out, in % of ``k_ov``.

.. list-table:: Fits to the COPs of the full cycle, means of the ten units
    :name: validation-calibrated-measures
    :header-rows: 1
    :widths: 25 25 25 25

    * - Error made small
      - MAPE, rows fitted [%]
      - MAPE, rows held out [%]
      - Spread of ``k_ov`` [%]
    * - MAPE
      - 4.75
      - 5.58
      - 3.4
    * - RMSE
      - 5.26
      - 5.61
      - 1.8

Both predict the rows held out equally well. The fit uses the MAPE because it is
the error these pages report, it counts a deviation in % the same at a low and at
a high COP, and it cannot end above that of the default maps; with the RMSE it
does on three of the ten units. Its drawback is that ``k_ov`` depends more on single
rows. The spread is largest, 12 %, for WH-WXG09ME8: from 0.68 to 0.84 its MAPE
changes by less than 0.2 percentage points. The errors of the rows held out,
5.58 % here and 5.38 % in the table above, differ mainly on this unit.

The COPs and the fits of every unit are in
``validation/results/calibration_method/``.


Citations
=========

- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
