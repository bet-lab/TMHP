.. _concepts:

============
Model theory
============

Follow heat from the source through the refrigerant cycle to the tank or
room. For help interpreting a simulation, see :doc:`/results/index`.

.. grid:: 2
    :gutter: 3

    .. grid-item-card:: Why physics-based?
        :link: why-physics-based
        :link-type: doc

        Trade-offs versus empirical curve-fit models — what you give
        up, what you gain, and where the compute goes.

    .. grid-item-card:: Cycle architecture
        :link: cycle-architecture
        :link-type: doc

        How source side, refrigerant cycle, and sink side connect,
        and how the model families reuse the same core cycle.

    .. grid-item-card:: Refrigerants and CoolProp
        :link: refrigerant-and-coolprop
        :link-type: doc

        Subcritical vs supercritical operation, why CoolProp is the
        backing dependency, and how to swap refrigerants safely.

    .. grid-item-card:: How the compressor efficiency maps work
        :link: compressor-efficiency
        :link-type: doc

        What the cycle takes from the compressor, the form of the
        default maps, and an interactive map explorer.

    .. grid-item-card:: Scope and limits
        :link: scope-and-limits
        :link-type: doc

        What the models refuse, what they simplify, and how each
        limit shows in a result.

Theory by model
===============

.. container:: next-steps

   **Hot water** · :doc:`Air (ASHPB) <models/ashpb>` · :doc:`Ground (GSHPB) <models/gshpb>` · :doc:`Water (WSHPB) <models/wshpb>`

   **Space conditioning** · :doc:`Air (ASHP) <models/ashp>` · :doc:`Ground (GSHP) <models/gshp>`

   **Shared submodels** · :doc:`Compressor </concepts/shared/compressor>` · :doc:`Frost and defrost </concepts/shared/frost>` · :doc:`Ground response </concepts/shared/ground-response>` · :doc:`Ground-loop flow </concepts/shared/ground-flow>`

.. toctree::
    :maxdepth: 1
    :hidden:

    why-physics-based
    cycle-architecture
    refrigerant-and-coolprop
    compressor-efficiency
    scope-and-limits
    models/ashpb
    models/gshpb
    models/wshpb
    models/ashp
    models/gshp
    shared/index
