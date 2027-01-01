.. _ashpb-compressor-calibration:

=======================================
Calibrate the compressor to a catalogue
=======================================

:func:`tmhp.calibrate_compressor` finds the scale (``compressor_scale``, see
Default compressor efficiencies in :doc:`/concepts/models/ashpb`) that makes a
model follow a product's published operating points. Give it a function that
builds the model for a scale, and the catalogue as a table::

    import pandas as pd
    from tmhp import AirSourceHeatPumpBoiler, calibrate_compressor

    def make_model(scale):
        return AirSourceHeatPumpBoiler(ref="R32", hp_capacity=9000.0, V_cmp_ref=42e-6, compressor_scale=scale)

    table = pd.read_csv("catalogue.csv")  # outdoor air, leaving water, heating duty [W], COP
    cal = calibrate_compressor(make_model, table, columns={"T0": "air_C", "T_w_out": "water_C", "Q": "Q_W", "cop": "COP"})
    model = make_model(cal.scale)          # the calibrated machine
    print(cal.adopted_stage, cal.scale)
    cal.plot_parity(); cal.plot_stages(); cal.plot_map("eta_ov")

Each row is solved with ``analyze_steady`` at the EN 14511 water boundary --
the water enters the standard's rise below the leaving temperature, at the
flow that carries the published duty -- as the validation harness and the
EnergyPlus plugin do. ``table="duty"`` (the default) reads rows at a published
duty; ``table="max_capacity"`` reads a maximum-capacity table. For each row
the model is asked for 1.5 times the row's duty and must stop at its capacity
ceiling below that request; the row's duty and COP are then compared with the
ceiling's. A published discharge temperature
(``T_dis``) and compressor speed (``rps``) are used when the table has them.

.. chart:: xy-chart
   :data: calibration-points
   :name: calibration-points-chart
   :alt: Deviation of the model COP from the catalogue for four units, point by point, before and after calibration. The mean deviation goes from −5.1 to 0.0 % for the R32 unit, from −2.9 to 0.0 % for the 9 kW R410A unit, from 7.3 to −0.5 % for the 16 kW R410A unit and from 4.9 to 0.1 % for the R290 unit.

   The deviation of the model at every fitted catalogue point of four heat pumps,
   with the default compressor maps and with the calibrated ones.

One scale describes the whole machine, so it moves the points together. It
removes the mean deviation and leaves most of the scatter: the mean absolute
deviation of the R32 unit goes from 6.7 to 5.6 %, of the 9 kW R410A unit from 3.9
to 3.4 %, of the 16 kW R410A unit from 8.9 to 7.1 % and of the R290 unit from 5.1
to 2.7 %. The four are the units whose calibration passes the adoption rule below;
the other six of the :ref:`calibrated catalogues <validation-calibrated-parity>`
keep the default maps.

The factors are fitted in nested stages, each refitting all its free factors
and judged against the last adopted one:

.. list-table::
    :header-rows: 1
    :widths: 10 40 50

    * - Stage
      - Free factors
      - Free only when
    * - L0
      - ``k_ov`` (and ``k_v``)
      - ``k_v``: the table gives the speed, or is a maximum-capacity table
    * - L1
      - also ``k_f``
      - the table gives the discharge temperature (a heating COP sees
        ``eta_ov`` and ``f_loss`` together)
    * - M1, M2
      - also ``delta_N``, then ``w_N``
      - always
    * - M3
      - also ``delta_r``, ``w_r``
      - always

A stage is adopted when its 5-fold cross-validated RMSE of
``ln(COP_model / COP_catalogue)`` drops by at least 10 % against the last
adopted stage, each new factor's 95 % interval excludes its identity, no two
free factors correlate beyond ``|rho| = 0.95``, and no new factor rests on its
search bound (:class:`~tmhp.compressor_calibration.AdoptionRule`). **The
thresholds of the rule have no study behind them**; ``rule=AdoptionRule(...)``
sets others. The interval is
the linearised one at the optimum (Student t on the residual degrees of
freedom); read it as how flat the error valley is, not as a probability,
since a catalogue's residuals are mostly the model's systematic gap. A factor
the table cannot locate stays at its identity and is reported
``"unidentified"``; one fitted in a stage that was not adopted is reported
``"not_adopted"`` with its estimate. Rows the default model cannot solve (a
duty above its ceiling, a duty without an operating point) are left out before
the fit and listed in ``cal.excluded``; if it solves none, a ``ValueError``
gives the reasons. A row a candidate cannot solve counts
with a fixed residual (:data:`~tmhp.compressor_calibration.FAIL_RESIDUAL`).
Diagnostics -- a discharge below the isentropic one with the shell loss it
implies, maps read outside their data -- are reported per row and never
reject a row or a candidate.

``cal.to_dict()`` is a JSON-safe record and
:meth:`~tmhp.compressor_calibration.CompressorCalibration.from_dict` reads it
back; a record fitted on other default maps (another
``COEFFICIENT_VERSION``) is refused, since the same factors on other maps
describe another machine. Limitation: ``k_ov`` and ``k_f`` move
independently, so the shell heat loss is not tied to the overall efficiency.
The validation harness has no catalogue adapter for ASHP (air-to-air;
:doc:`/concepts/models/ashp`). The calibrated parity of the air-to-water catalogues is in
:ref:`validation-calibrated-parity`.
