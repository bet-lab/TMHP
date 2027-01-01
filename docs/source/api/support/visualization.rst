=============
Visualization
=============

Plotting facade, Mollier-style refrigerant diagrams (T-h, P-h, T-s) and the
fixed compressor-map and calibration figures.

Plotting facade
===============

The diagram functions are defined in :mod:`tmhp.mollier_diagram` and
the simulation summary in :func:`tmhp.simulation_summary.print_simulation_summary`.

.. automodule:: tmhp.visualization
    :members:
    :undoc-members:
    :show-inheritance:

Mollier diagrams
================

.. automodule:: tmhp.mollier_diagram
    :members:
    :undoc-members:
    :show-inheritance:

Compressor maps and calibration figures
=======================================

Three figures, always drawn the same way, for recording a compressor map
change or a catalogue calibration. Each is drawn in the dartwork-mpl
``scientific`` preset at the width of two journal columns (17 cm), whatever
style the caller has set, and leaves the caller's ``rcParams`` as they were;
every panel has its own tick labels. Every linear axis
has an explicit ``(min, max, interval)`` with ticks at both ends (the log
pressure-ratio axis is exempt), tick labels carry only the decimals the
interval needs, percent is written ``(%)`` and units ``[unit]``, panel titles
name quantities in words, and each map row has its own upright colour bar
right of its last panel that shows its two end values, with no triangular
ends (values beyond the fixed levels take the end colours).

* :func:`~tmhp.compressor_plots.plot_compressor_map` -- one compressor
  quantity (``eta_ov``, ``eta_v`` or ``f_loss``) over pressure ratio and speed
  at fixed evaporating temperatures (−15, 0 and 10 °C by default); row 1
  *before*, row 2 *after*. ``eta_ov`` is drawn for the model's refrigerant, or
  for ``refrigerant`` (R290 by default) when no model is given. Each cycle model (ASHPB, GSHPB, WSHPB, ASHP and
  GSHP) has it as a method, ``model.plot_compressor_map()``, with the model's
  scaled maps as *after* and the default maps as *before*. The curve-fit
  ``GroundSourceHeatPumpEmpirical`` has no compressor map and no such method.
* :func:`~tmhp.compressor_plots.plot_calibration_stages` -- COP RMSE and MAPE
  after each stage of a fit made in stages, fitted and cross-validated.
  :func:`tmhp.calibrate_compressor` fits one factor and has no stages.
* :func:`~tmhp.compressor_plots.plot_cop_parity` -- model against catalogue
  COP, before and after, with the error scores.

.. code-block:: python

    from tmhp import AirSourceHeatPumpBoiler
    from tmhp.compressor_efficiency import CompressorMapScale

    scale = CompressorMapScale(k_ov=1.2)
    model = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R290", compressor_scale=scale)
    fig = model.plot_compressor_map()  # default maps (top) vs this model's scaled maps (bottom)

.. automodule:: tmhp.compressor_plots
    :members:
    :show-inheritance:
