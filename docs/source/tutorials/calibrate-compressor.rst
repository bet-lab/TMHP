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
    cal.plot_parity(); cal.plot_map("eta_ov", refrigerant=model.ref)

The outdoor air, the leaving water, the heating capacity and the COP of each
operating point are all it needs. Each row is solved with ``analyze_steady`` at
the EN 14511 water boundary -- the water enters the standard's rise below the
leaving temperature, at the flow that carries the published capacity -- as the
validation harness and the EnergyPlus plugin do. A catalogue of 15 rows takes a
few seconds.

.. chart:: xy-chart
   :data: calibration-points
   :name: calibration-points-chart
   :alt: Deviation of the model COP from the catalogue for three units, point by point, before and after calibration. The mean deviation goes from −3.2 to −0.7 % for the R32 unit, from 8.3 to −0.1 % for the R410A unit and from 1.8 to 0.3 % for the R290 unit.

   The deviation of the model at every fitted catalogue point of three heat pumps,
   with the default compressor maps and with the calibrated ones.

One factor moves the points of a machine together and leaves most of their
scatter: the mean absolute deviation of the R32 unit goes from 3.4 to 2.5 %, of
the R410A unit from 8.7 to 3.8 % and of the R290 unit from 4.5 to 4.1 %.
:ref:`validation-calibrated-parity` has these and seven other units.

What the factor changes
=======================

A compressor of overall efficiency 0.65 takes 1/0.65 = 1.54 times the electricity
of an ideal, isentropic compression: that electricity and another 0.54 of it.
``k_ov`` multiplies this additional part, ``1/eta_ov - 1``, by the same number at
every operating point. With ``k_ov`` = 1.27 the additional part is 0.69 and the
overall efficiency 0.59. The contours of the map stay where they are, and their
values change.

The other two maps stay as they are. At a given capacity the volumetric
efficiency changes the speed and hardly the COP, and a heating COP does not tell
the heat-loss share from the overall efficiency.

.. _calibration-cop-curve:

COP as a function of the factor
===============================

The fit has to know the COP of every catalogue row at any ``k_ov``. One full cycle
is enough to compute it. The energy of 1 kg of refrigerant shows how. This is
WH-MXC09J3E8 at 7 °C outdoors and 45 °C water, with the default maps:

.. list-table:: Energy for 1 kg of refrigerant [kJ]
    :name: calibration-energy-of-a-kilogram
    :header-rows: 1
    :widths: 52 20 28

    * - Quantity
      - ``k_ov`` = 1
      - Any ``k_ov``
    * - Isentropic compression
      - 53.0
      - 53.0
    * - Additional electricity
      - 28.6
      - 28.6 ``k_ov``
    * - Outdoor fan
      - 2.2
      - 2.2
    * - **Electricity**
      - **83.7**
      - **55.1 + 28.6** ``k_ov``
    * - Heat from the outdoor air
      - 242.1
      - 242.1
    * - Compressor electricity that reaches the refrigerant
      - 70.2
      - 45.6 + 24.6 ``k_ov``
    * - **Heat to the water**
      - **312.3**
      - **287.7 + 24.6** ``k_ov``

Of the compressor's electricity 0.861 reaches the refrigerant (``1 - f_loss``). Both
sums are straight lines in ``k_ov``, and the COP is one divided by the other:

.. math::

    \mathrm{COP} = \frac{287.7 + 24.6\,k_{ov}}{55.1 + 28.6\,k_{ov}}

All four numbers come from the cycle at ``k_ov`` = 1. The equation takes the
temperatures of the cycle as fixed, and with them the heat that 1 kg takes from the
outdoor air. It also takes the compressor speed as fixed, at which the maps are
read. Both move a little with ``k_ov``: here the evaporating temperature rises from
0.7 to 0.9 °C between 0.7 and 1.3, and the speed falls from 34.3 to 32.5 rev/s. So
the curve is close to the full cycle, but not equal to it.

.. chart:: xy-chart
   :data: cop-by-k-ov
   :name: cop-by-k-ov-chart
   :alt: COP of WH-MXC09J3E8 at 45 °C water against k_ov at three outdoor temperatures. At 7 °C it falls from 4.33 at k_ov 0.5 to 2.94 at 2. The full cycles lie within 3.1 % of the curves at 7 and 25 °C and within 0.5 % at −7 °C.

   The COP of WH-MXC09J3E8 at 45 °C water. Each curve is computed from the full
   cycle at ``k_ov`` = 1. The points are full cycles. At −7 °C the point at 2
   is missing: the limit of the discharge gas holds the unit below its published
   capacity there.

How the factor is found
=======================

#. Solve every row with the full cycle at ``k_ov`` = 1, the default maps.
#. From these cycles compute the COP of every row at each ``k_ov`` from 0.3 to 3 in
   steps of 0.001. Take the ``k_ov`` with the smallest mean absolute COP error, the
   mean of ``abs(COP_model / COP_catalogue - 1)`` over the rows.
#. Solve every row with the full cycle at this ``k_ov`` and go back to 2 with these
   cycles, until it gives a ``k_ov`` that has been solved and no row has been left
   out since.

The result is the solved ``k_ov`` with the smallest mean absolute error. So the fit
never ends with a larger one than the default maps, and every COP it reports is of a
full cycle. :ref:`validation-calibrated-method` compares it with a search in full
cycles alone.

Reading the result
==================

``cal.points`` lists every catalogue row with its COP before and after the fit and
the relative error of both. One factor moves all rows in the same direction, so
some end further from the catalogue than they were; they are listed, not limited.
``error_held_out`` is the error of a row at the ``k_ov`` of a second fit, to all
other rows: what to expect at an operating point the table does not have.
``cal.mean_abs_error`` has the means of the three.

A row the model does not solve at one of the values -- a capacity above its
ceiling, or one without an operating point -- is left out and listed in
``cal.excluded`` with that ``k_ov`` and the reason. A larger ``k_ov`` makes the
discharge gas hotter, so the fit can lose a row that the default maps solve. If no
row is left, a ``ValueError`` counts the reasons. A warning says when ``k_ov`` ends
on a limit of its range, 0.3 to 3, outside which a value may fit better. A
discharge below the isentropic one, with the shell loss it implies, and maps read
outside their data are reported per row and never reject one.

``cal.to_dict()`` is a JSON-safe record and
:meth:`~tmhp.compressor_calibration.CompressorCalibration.from_dict` reads it
back; a record fitted on other default maps (another ``COEFFICIENT_VERSION``) is
refused, since the same factor on other maps describes another machine.

Limitation: ``k_ov`` leaves the heat-loss share alone, so the shell heat loss is not
tied to the overall efficiency. The library has no adapter for air-to-air
catalogues (:doc:`/concepts/models/ashp`).
