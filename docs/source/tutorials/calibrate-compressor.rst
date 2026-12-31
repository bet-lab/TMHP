.. _ashpb-compressor-calibration:

=======================================
Calibrate the compressor to a catalogue
=======================================

:func:`tmhp.calibrate_compressor` makes a model follow a product's published
operating points. It finds one number, ``k_ov``, which scales the overall
efficiency of the default compressor maps (``compressor_scale``, see Default
compressor efficiencies in :doc:`/concepts/models/ashpb`). Give it a function
that builds the model for a scale, and the catalogue as a table::

    import pandas as pd
    from tmhp import AirSourceHeatPumpBoiler, calibrate_compressor

    def make_model(scale):
        return AirSourceHeatPumpBoiler(ref="R32", hp_capacity=9000.0, V_cmp_ref=42e-6, compressor_scale=scale)

    table = pd.read_csv("catalogue.csv")  # outdoor air, leaving water, heating capacity [W], COP
    cal = calibrate_compressor(make_model, table, columns={"T0": "air_C", "T_w_out": "water_C", "Q": "Q_W", "cop": "COP"})
    model = make_model(cal.scale)          # the calibrated machine
    print(cal.k_ov, cal.mean_abs_error)
    cal.plot_parity(); cal.plot_map("eta_ov")

The outdoor air, the leaving water, the heating capacity and the COP of each
operating point are all it needs. Each row is solved with ``analyze_steady`` at
the EN 14511 water boundary -- the water enters the standard's rise below the
leaving temperature, at the flow that carries the published capacity -- as the
validation harness and the EnergyPlus plugin do. A catalogue of 15 rows takes
about a second.

.. chart:: xy-chart
   :data: calibration-points
   :name: calibration-points-chart
   :alt: Deviation of the model COP from the catalogue for three units, point by point, before and after calibration. The mean deviation goes from −4.8 to 0.0 % for the R32 unit, from 6.0 to −0.6 % for the R410A unit and from 4.8 to −0.3 % for the R290 unit.

   The deviation of the model at every fitted catalogue point of three heat pumps,
   with the default compressor maps and with the calibrated ones.

One factor moves the points of a machine together. It removes the mean
deviation and leaves most of the scatter: the mean absolute deviation of the R32
unit goes from 6.5 to 5.6 %, of the R410A unit from 8.8 to 7.6 % and of the R290
unit from 4.9 to 4.3 %. :ref:`validation-calibrated-parity` has these and seven
other units.

What the factor changes
=======================

A compressor of overall efficiency 0.63 takes 1/0.63 = 1.59 times the electricity
of an ideal, isentropic compression: that electricity and another 0.59 of it.
``k_ov`` multiplies this additional part, ``1/eta_ov - 1``, by the same number at
every operating point. With ``k_ov`` = 1.27 the additional part is 0.75 and the
overall efficiency 0.57. The contours of the map stay where they are, and their
values change.

The other two maps stay as they are. At a given capacity the volumetric
efficiency changes the speed and hardly the COP, and a heating COP does not tell
the heat-loss share from the overall efficiency.

.. _calibration-cop-curve:

COP as a function of the factor
===============================

The fit has to know the COP of every catalogue row at any ``k_ov``. The energy of
1 kg of refrigerant shows its form. This is WH-MXC09J3E8 at 7 °C outdoors and
45 °C water, with the default maps:

.. list-table:: Energy for 1 kg of refrigerant [kJ]
    :name: calibration-energy-of-a-kilogram
    :header-rows: 1
    :widths: 52 20 28

    * - Quantity
      - ``k_ov`` = 1
      - Any ``k_ov``
    * - Isentropic compression
      - 52.4
      - 52.4
    * - Additional electricity
      - 30.9
      - 30.9 ``k_ov``
    * - Outdoor fan
      - 2.6
      - 2.6
    * - **Electricity**
      - **85.9**
      - **55.0 + 30.9** ``k_ov``
    * - Heat from the outdoor air
      - 242.2
      - 242.2
    * - Compressor electricity that reaches the refrigerant
      - 71.8
      - 45.1 + 26.6 ``k_ov``
    * - **Heat to the water**
      - **314.0**
      - **287.3 + 26.6** ``k_ov``

Of the compressor's electricity 0.862 reaches the refrigerant (``1 - f_loss``). Both
sums are straight lines in ``k_ov``, and the COP is one divided by the other. With
both divided by 55.0 it reads

.. math::

    \mathrm{COP} = \frac{a + b\,k_{ov}}{1 + g\,k_{ov}}

The temperatures of the cycle also move a little with ``k_ov``: here the
evaporating temperature rises from 1.0 to 1.4 °C between 0.74 and 1.35. The three
constants are therefore not taken from one cycle. Each row is solved with the full
cycle at three values of ``k_ov``, and its curve goes through the three COPs.

.. chart:: xy-chart
   :data: cop-by-k-ov
   :name: cop-by-k-ov-chart
   :alt: COP of WH-MXC09J3E8 at 45 °C water against k_ov at three outdoor temperatures. At 7 °C it falls from 4.26 at k_ov 0.5 to 2.91 at 2. The full cycles the curves do not use lie on them, except two at −7 °C, which lie above: by 0.3 % at 1.6, by 1.0 % at 2.

   The COP of WH-MXC09J3E8 at 45 °C water. Each curve goes through the full cycles
   at ``k_ov`` = 1/1.35, 1 and 1.35; the other points are full cycles it does not
   use.

A curve holds as long as the cycle keeps its settings. At −7 °C the discharge gas
reaches its limit at a ``k_ov`` of about 1.4, and the model lowers the suction
superheat (:doc:`/concepts/shared/discharge-limit`): from there on the curve is
low.

How the factor is found
=======================

#. Solve every row with the full cycle at ``k_ov`` = 1/1.35, 1 and 1.35 and put the
   curve through the three COPs.
#. Take the ``k_ov`` with the smallest sum of squared
   ``ln(COP_curve / COP_catalogue)`` over the rows.
#. Solve every row with the full cycle at this ``k_ov``, put its COP in the place
   of the nearest of the three, and go back to 2 until ``k_ov`` moves by less than
   0.1 %.

The curves only find ``k_ov``. Every COP the calibration reports is of a full
cycle. :ref:`validation-calibrated-method` compares other start values and other
measures of the error.

Reading the result
==================

``cal.points`` lists every catalogue row with its COP before and after the fit and
the relative error of both. One factor moves all rows in the same direction, so
some end further from the catalogue than they were; they are listed, not limited.
``error_held_out`` is the error of a row at the ``k_ov`` fitted without it (five
folds): what to expect at an operating point the table does not have.
``cal.mean_abs_error`` has the means of the three.

A row the model does not solve at one of the values -- a capacity above its
ceiling, or one without an operating point -- is left out and listed in
``cal.excluded`` with that ``k_ov`` and the reason. If no row is left, a
``ValueError`` counts the reasons. A warning says when ``k_ov`` ends on a limit of
its range, 0.3 to 3: the machine is then further from the default maps than one
factor reaches. A discharge below the isentropic one, with the shell loss it
implies, and maps read outside their data are reported per row and never reject
one.

``cal.to_dict()`` is a JSON-safe record and
:meth:`~tmhp.compressor_calibration.CompressorCalibration.from_dict` reads it
back; a record fitted on other default maps (another ``COEFFICIENT_VERSION``) is
refused, since the same factor on other maps describes another machine.

Limitation: ``k_ov`` leaves the heat-loss share alone, so the shell heat loss is not
tied to the overall efficiency. The library has no adapter for air-to-air
catalogues (:doc:`/concepts/models/ashp`).
