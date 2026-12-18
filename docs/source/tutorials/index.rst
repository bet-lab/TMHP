.. _tutorials:

=============
How-to guides
=============

After the :doc:`quick start </getting-started/quickstart>`, choose the
calculation you want to run. Each guide includes Python you can adapt to
your equipment and load.

.. container:: next-steps

   :doc:`Set up a model and read its results <configuration-results>`.
   Group inputs by component and inspect a steady point or a time series.

   :doc:`Run space conditioning and water heating examples <source-workflows>`.
   Compare the source conditions and load signs for each application.

   :doc:`Simulate a day of hot water use <realistic-dynamic-simulation>`.
   Supply draws and outdoor temperatures, follow the thermostat and save
   the results as CSV.

   :ref:`Calculate annual electricity use <annual-electricity>`.
   Convert step-average power to energy over the full schedule.

   :ref:`Preheat mains water with a solar collector <solar-preheat-example>`.
   Compare compressor energy with and without preheating.

   :doc:`Swap refrigerants <swap-refrigerant>`. Compare pressures, power
   and COP for four refrigerants at a common operating point.

   :doc:`Plot the refrigerant cycle <visualize-the-cycle>`. Locate all
   seven states on a pressure–enthalpy diagram.

For the next step, :doc:`diagnose unexpected results </results/index>`
or :doc:`connect to EnergyPlus or an FMI master </integrations/index>`.

.. toctree::
    :maxdepth: 1
    :hidden:

    configuration-results
    source-workflows
    realistic-dynamic-simulation
    swap-refrigerant
    visualize-the-cycle
