=============
API Reference
=============

Open a model's class reference for constructor parameters, return
types and simulation methods. To start with an example,
:doc:`choose a model </models/index>`.

.. container:: next-steps

   **Hot water** · :ref:`Air (ASHPB) <ashpb-api>` · :ref:`Ground (GSHPB) <gshpb-api>` · :ref:`Water (WSHPB) <wshpb-api>`

   **Space conditioning** · :ref:`Air (ASHP) <ashp-api>` · :ref:`Ground (GSHP) <gshp-api>`

   **Outputs** · :doc:`Result keys </concepts/result-keys>` · :doc:`Failure reasons </concepts/failure-reason-semantics>`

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

        Implementation reference for the FMI co-simulation and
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

    support/index
