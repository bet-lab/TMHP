.. The page's title before it was shortened: saved links to it keep working.

.. _ground-source-space-conditioning-api-gshp:

========
GSHP API
========

For a worked example, see the :doc:`GSHP guide </models/gshp>`.
The empirical model uses :meth:`~tmhp.GroundSourceHeatPumpEmpirical.system_update`
in place of the cycle model’s simulation methods.

.. container:: reference-links

   :meth:`~tmhp.GroundSourceHeatPump.analyze_steady`
   :meth:`~tmhp.GroundSourceHeatPump.analyze_dynamic`
   :doc:`Result keys </results/result-keys>`

GroundSourceHeatPump
====================

.. automodule:: tmhp.ground_source_heat_pump
    :members:
    :undoc-members:
    :show-inheritance:

GroundSourceHeatPumpEmpirical
=============================

.. automodule:: tmhp.gshp_empirical
    :members:
    :undoc-members:
    :show-inheritance:

Deprecated arguments
====================

The :class:`~tmhp.GroundSourceHeatPump` constructor still accepts these older names, each
with a ``DeprecationWarning``; pass the arguments under *Use instead*.

.. deprecated-arguments:: GroundSourceHeatPump
