=============
API reference
=============

Import the model classes directly from ``tmhp``. Each model page
lists constructor parameters, simulation methods and return types.
For a worked example, :doc:`choose a model </models/index>` or
:doc:`set up a model and read results </tutorials/configuration-results>`.

The public names are the classes and functions of ``tmhp.__all__``, which
this page lists, and the module paths ``tmhp.<module>`` and
``tmhp.<module>.<name>`` of the support pages, for example
``from tmhp.subsystems import SolarThermalCollector``. Other names that
``tmhp`` still answers at the top level, such as ``tmhp.K2C`` for
``tmhp.calc_util.K2C``, raise a ``DeprecationWarning`` that gives the module
path. They are removed in the release after 0.1.0.

Model classes
=============

.. container:: next-steps

   **Hot water** · :doc:`Air (ASHPB) <models/ashpb>` · :doc:`Ground (GSHPB) <models/gshpb>` · :doc:`Water (WSHPB) <models/wshpb>`

   **Space conditioning** · :doc:`Air (ASHP) <models/ashp>` · :doc:`Ground (GSHP) <models/gshp>` · :class:`Empirical ground model <tmhp.GroundSourceHeatPumpEmpirical>`

   **Solar collectors** · :class:`Air preheat <tmhp.ASHPB_STC_preheat>` · :class:`Air tank loop <tmhp.ASHPB_STC_tank>` · :class:`Ground preheat <tmhp.GSHPB_STC_preheat>` · :class:`Ground tank loop <tmhp.GSHPB_STC_tank>` · :class:`Borehole charging <tmhp.GSHPB_STC_ground>` · :class:`Routed loop <tmhp.GSHPB_STC_routed>`

   **Photovoltaics and batteries** · :class:`Air <tmhp.ASHPB_PV_ESS>` · :class:`Ground <tmhp.GSHPB_PV_ESS>`

Configuration and diagnostics
=============================

* **Grouped inputs and outputs** · :doc:`configuration` in ``tmhp.configuration``
* **Operating points** · :class:`~tmhp.StandardCondition` · :class:`~tmhp.DefrostModel` · :func:`~tmhp.default_solar_router`
* **Compressor calibration** · :class:`~tmhp.CompressorMapScale` · :func:`~tmhp.calibrate_compressor` · :class:`~tmhp.CompressorCalibration` · :func:`~tmhp.check_pr_envelope`
* **Operating limits** · :class:`~tmhp.OperatingLimitWarning` · :func:`~tmhp.summarize_operating_limits` · :doc:`Results and troubleshooting </results/index>`

Support modules
===============

Lower-level building blocks used by the system models.

.. grid:: 1 1 2 2
    :gutter: 3

    .. grid-item-card:: Refrigerant & thermodynamics
        :link: support/refrigerant-thermo
        :link-type: doc

        CoolProp state-point helpers, cycle analysis, and
        COP correlations.

    .. grid-item-card:: Heat transfer & exchangers
        :link: support/heat-transfer
        :link-type: doc

        ε-NTU heat exchanger model, air-side fan and
        heat-exchanger calculations, and borehole g-function.

    .. grid-item-card:: Demand & weather
        :link: support/demand-weather
        :link-type: doc

        Outdoor air temperature utilities and domestic hot
        water demand profiles.

    .. grid-item-card:: Subsystems
        :link: support/subsystems
        :link-type: doc

        Solar thermal collector, photovoltaic system,
        energy storage system, and UV treatment.

    .. grid-item-card:: Simulation helpers
        :link: support/simulation
        :link-type: doc

        Per-step dynamic context, energy / exergy helpers,
        and stdout summary tables.

    .. grid-item-card:: Integrations
        :link: support/integrations
        :link-type: doc

        Classes and functions of the FMI co-simulation and
        EnergyPlus Python Plugin adapters. For usage guides, see
        :doc:`../integrations/index`.

    .. grid-item-card:: Visualization
        :link: support/visualization
        :link-type: doc

        Plotting facade, Mollier (T-h / P-h / T-s)
        diagrams and the compressor-map figures.

    .. grid-item-card:: Utilities & constants
        :link: support/utilities
        :link-type: doc

        Unit-conversion helpers and physical constants.

.. toctree::
    :maxdepth: 2
    :hidden:

    models/ashpb
    models/gshpb
    models/wshpb
    models/ashp
    models/gshp
    configuration
    support/index
