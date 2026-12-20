.. _tutorials:

=============
How-to guides
=============

After the :doc:`quick start </getting-started/quickstart>`, choose the
calculation you want to run. Each guide includes Python you can adapt to
your equipment and load.

.. container:: next-steps

   :doc:`Set up a model and read results <configuration-results>`.
   Group inputs by component and inspect a steady point or a time series.

   :doc:`Check a machine at the standard conditions <standard-conditions>`.
   Solve the standard test conditions of its kind and see which ones it
   runs at the nameplate duty.

   :doc:`Simulate a day of hot water use <realistic-dynamic-simulation>`.
   Supply draws and outdoor temperatures, follow the thermostat and save
   the results as CSV.

   :doc:`Heat and cool a room over a day <heat-and-cool-a-room>`.
   Pass a signed load schedule to an ASHP (air-to-air) or a GSHP.

   :doc:`Calculate annual electricity and COP <annual-electricity>`.
   Convert step-average power to energy over the full schedule.

   :doc:`Heat water from a ground or water loop <hot-water-from-a-loop>`.
   Run the GSHPB and the WSHPB on the same draws.

   :doc:`Preheat mains water with a solar collector <solar-preheat>`.
   Compare compressor energy with and without preheating.

   :doc:`Configure a borehole field <borehole-field>`.
   Describe the boreholes and the ground, and compare fields over a run.

   :doc:`Compare refrigerants <swap-refrigerant>`. Compare pressures, power
   and COP for four refrigerants at a common operating point.

   :doc:`Calibrate the compressor to a catalogue <calibrate-compressor>`.
   Fit the compressor maps to a product's published operating points.

   :doc:`Plot the refrigerant cycle <visualize-the-cycle>`. Locate all
   seven states on a pressure–enthalpy diagram.

For the next step, :doc:`diagnose unexpected results </results/index>`
or :doc:`connect to EnergyPlus or an FMI master </integrations/index>`.

.. toctree::
    :maxdepth: 1
    :hidden:

    configuration-results
    standard-conditions
    realistic-dynamic-simulation
    heat-and-cool-a-room
    annual-electricity
    hot-water-from-a-loop
    solar-preheat
    borehole-field
    swap-refrigerant
    calibrate-compressor
    visualize-the-cycle
