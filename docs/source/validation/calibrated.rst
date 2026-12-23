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
      - 10/15
      - default
      - --
      - 6.43 → 6.43
      - −3.98 → −3.98
      - 0.080 → 0.080
    * - WH-MXC12J9E8
      - 10/15
      - default
      - --
      - 4.60 → 4.60
      - +1.41 → +1.41
      - 0.054 → 0.054
    * - WH-MXC16J9E8
      - 10/15
      - default
      - --
      - 12.51 → 12.51
      - +12.51 → +12.51
      - 0.128 → 0.128
    * - WH-UQ09HE8
      - 15/15
      - L0
      - ``k_ov`` 0.888
      - 3.88 → 3.45
      - −2.88 → +0.04
      - 0.051 → 0.046
    * - WH-UQ12HE8
      - 15/15
      - default
      - --
      - 4.51 → 4.51
      - +1.40 → +1.40
      - 0.052 → 0.052
    * - WH-UQ16HE8
      - 18/18
      - default
      - --
      - 8.89 → 8.89
      - +7.28 → +7.28
      - 0.110 → 0.110
    * - WH-WXG09ME8
      - 15/15
      - default
      - --
      - 9.46 → 9.46
      - −5.65 → −5.65
      - 0.108 → 0.108
    * - WH-WXG12ME8
      - 15/15
      - default
      - --
      - 4.25 → 4.25
      - −2.08 → −2.08
      - 0.055 → 0.055
    * - WH-WXG16ME8
      - 12/15
      - M1
      - ``k_ov`` 1.030, ``delta_N`` +33.1 rev/s
      - 5.03 → 2.67
      - +4.92 → +0.07
      - 0.072 → 0.040
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 9/15
      - default
      - --
      - 3.37 → 3.37
      - −1.50 → −1.50
      - 0.046 → 0.046

Pooled over the 129 fitted rows, MAPE falls from 6.34 to 6.07 % and the bias
goes from +1.07 to +0.96 %; the cross-validated ln-RMSE from 0.081 to 0.079.
The MAPE and bias are of the fit to all rows of a unit; the cross-validated
value is the one that judges a stage. One unit adopts the level ``k_ov``
alone (WH-UQ09HE8); WH-WXG16ME8 adopts a shift of the peak speed as well;
the other eight keep the default maps (cross-validated gain below 10 %, or no
factor identified). WH-MXC16J9E8, the outlier at +12.5 %, is among them. A
level ``k_ov`` of 1.17 fits its rows to 7.7 % MAPE, but its cross-validated
ln-RMSE is above the default maps' (0.175 against 0.128). One of the five
folds holds out the A2/W60 row with one other; the factor fitted on the
remaining eight rows is 1.37, and with it the model falls short of the
published duty on that row (``capacity_short``). The failed row takes the
fixed residual of 0.5, which on its own gives a cross-validated ln-RMSE of
0.158, above the default maps' 0.128; the other nine rows score 0.078
without it. A larger ``k_ov`` leaves the cold rows short of their duty on
WH-UQ16HE8 as well (A−15/W55 from about 1.05, A−15/W50 from about 1.2): with
the suction dry at its superheat the compressor flat out has little capacity to
spare there, so the fit of its level stays near 1 and is refused. Shift stages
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
