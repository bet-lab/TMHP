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
      - ``k_ov`` 0.809
      - 6.70 → 5.64
      - −5.06 → +0.00
      - 0.082 → 0.070
    * - WH-MXC12J9E8
      - 15/15
      - default
      - --
      - 5.26 → 5.26
      - +2.00 → +2.00
      - 0.066 → 0.066
    * - WH-MXC16J9E8
      - 15/15
      - default
      - --
      - 12.71 → 12.71
      - +12.71 → +12.71
      - 0.130 → 0.130
    * - WH-UQ09HE8
      - 15/15
      - L0
      - ``k_ov`` 0.888
      - 3.86 → 3.44
      - −2.86 → +0.04
      - 0.051 → 0.046
    * - WH-UQ12HE8
      - 15/15
      - default
      - --
      - 4.52 → 4.52
      - +1.40 → +1.40
      - 0.052 → 0.052
    * - WH-UQ16HE8
      - 18/18
      - L0
      - ``k_ov`` 1.318
      - 8.89 → 7.11
      - +7.28 → −0.53
      - 0.110 → 0.083
    * - WH-WXG09ME8
      - 15/15
      - default
      - --
      - 9.37 → 9.37
      - −5.50 → −5.50
      - 0.107 → 0.107
    * - WH-WXG12ME8
      - 15/15
      - default
      - --
      - 4.13 → 4.13
      - −1.93 → −1.93
      - 0.053 → 0.053
    * - WH-WXG16ME8
      - 12/15
      - M1
      - ``k_ov`` 1.029, ``delta_N`` +33.2 rev/s
      - 5.06 → 2.70
      - +4.94 → +0.09
      - 0.072 → 0.041
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 10/15
      - default
      - --
      - 3.07 → 3.07
      - −1.31 → −1.31
      - 0.044 → 0.044

Pooled over the 145 fitted rows, MAPE falls from 6.55 to 5.98 % and the bias
goes from +1.30 to +0.75 %; the cross-validated ln-RMSE from 0.084 to 0.076.
The MAPE and bias are of the fit to all rows of a unit; the cross-validated
value is the one that judges a stage. Three units adopt the level ``k_ov``
alone (WH-MXC09J3E8, WH-UQ09HE8, WH-UQ16HE8); WH-WXG16ME8 adopts a shift of
the peak speed as well; the other six keep the default maps (cross-validated
gain below 10 %, or no factor identified). WH-MXC16J9E8, the outlier at
+12.7 %, is among them. A level ``k_ov`` of 1.37 fits its rows to 5.3 % MAPE,
but its cross-validated ln-RMSE is above the default maps' (0.139 against
0.130). One of the five folds holds out the A−15/W60 row
with two others; the factor fitted on the remaining twelve rows is 1.48, and
with it the model falls short of the published duty on that row
(``capacity_short``). The failed row takes the fixed residual of 0.5, which
on its own gives a cross-validated ln-RMSE of 0.129, nearly the default
maps' 0.130; the other fourteen rows score 0.052 without it, and the two
together put the stage above the default maps'. Shift stages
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
