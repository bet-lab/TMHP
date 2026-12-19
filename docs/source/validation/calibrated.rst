.. _validation-calibrated-parity:

=================
Calibrated parity
=================

:doc:`ashpb-parity` and :doc:`ashp-parity` run the default maps unchanged. To
model a particular machine, calibrate the maps to its catalogue
(:ref:`ashpb-compressor-calibration`). ``validation/calibration/run.py``
fits :func:`tmhp.calibrate_compressor`, with its defaults and its default
adoption rule, to each scored ASHPB (air-to-water) catalogue on the model the
parity harness builds, and writes the records, a summary and the fixed figures
of :mod:`tmhp.compressor_plots` to ``validation/results/calibration/``. The
tables print no discharge temperature and no speed, so only ``k_ov`` and the
shape factors are free; ``k_v`` and ``k_f`` are unidentified on every unit.

.. list-table:: COP after calibration, on the rows the default maps solve (MAPE and bias in %, ln-RMSE cross-validated 5-fold)
    :name: validation-calibrated-cop
    :header-rows: 1
    :widths: 24 8 9 22 13 13 11

    * - Unit
      - Rows fitted
      - Stage
      - Adopted factors
      - MAPE
      - Bias
      - CV ln-RMSE
    * - WH-MXC09J3E8
      - 15/15
      - L0
      - ``k_ov`` 0.817
      - 6.52 → 5.56
      - −4.84 → +0.00
      - 0.080 → 0.070
    * - WH-MXC12J9E8
      - 15/15
      - default
      - --
      - 5.24 → 5.24
      - +1.70 → +1.70
      - 0.066 → 0.066
    * - WH-MXC16J9E8
      - 15/15
      - default
      - --
      - 12.13 → 12.13
      - +12.13 → +12.13
      - 0.126 → 0.126
    * - WH-UQ09HE8
      - 15/15
      - default
      - --
      - 3.59 → 3.59
      - −2.32 → −2.32
      - 0.047 → 0.047
    * - WH-UQ12HE8
      - 15/15
      - default
      - --
      - 4.50 → 4.50
      - +1.21 → +1.21
      - 0.052 → 0.052
    * - WH-UQ16HE8
      - 18/18
      - L0
      - ``k_ov`` 1.269
      - 8.85 → 7.60
      - +6.03 → −0.57
      - 0.106 → 0.087
    * - WH-WXG09ME8
      - 15/15
      - default
      - --
      - 8.89 → 8.89
      - −4.84 → −4.84
      - 0.102 → 0.102
    * - WH-WXG12ME8
      - 15/15
      - default
      - --
      - 3.99 → 3.99
      - −1.71 → −1.71
      - 0.052 → 0.052
    * - WH-WXG16ME8
      - 12/15
      - M1
      - ``k_ov`` 1.019, ``delta_N`` +33.8 rev/s
      - 4.94 → 2.70
      - +4.78 → +0.09
      - 0.072 → 0.040
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 10/15
      - default
      - --
      - 3.04 → 3.04
      - −1.77 → −1.77
      - 0.045 → 0.045

Pooled over the 145 fitted rows, MAPE falls from 6.36 to 5.92 % and the bias
goes from +1.16 to +0.45 %; the cross-validated ln-RMSE from 0.081 to 0.075.
The MAPE and bias are of the fit to all rows of a unit; the cross-validated
value is the one that judges a stage. Two units adopt the level ``k_ov``
alone (WH-MXC09J3E8, WH-UQ16HE8); WH-WXG16ME8 adopts a shift of the peak
speed as well; the other seven keep the default maps (cross-validated gain
below 10 %, or no factor identified). WH-MXC16J9E8, the outlier at +12.1 %,
is among them. A level ``k_ov`` of 1.36 fits its rows to 5.2 % MAPE, but its
cross-validated ln-RMSE is above the default maps' (0.138 against 0.126).
One of the five folds holds out the A−15/W60 row
with two others; the factor fitted on the remaining twelve rows is 1.45, and
with it the model falls short of the published duty on that row
(``capacity_short``). The failed row takes the fixed residual of 0.5, which
alone puts the cross-validated ln-RMSE above the default maps'. Shift stages
are mostly refused because ``delta_N`` runs to its bound or gains little: a
heating table of 15 rows at a few duties locates the level of ``eta_ov``
well but says little about its shape. The ASHP (air-to-air) catalogues are
not calibrated here: the harness has no calibration adapter for them. The rows a unit's default model does
not solve (a published duty above its ceiling) are left out, as in the parity
tables.


Citations
=========

- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
