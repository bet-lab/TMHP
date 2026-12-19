.. The page's title before it was shortened: saved links to it keep working.

.. _ground-source-boiler-api-gshpb:

=========
GSHPB API
=========

For a worked example, see the :doc:`GSHPB guide </models/gshpb>`.
The solar and battery variants inherit the simulation methods of
:class:`~tmhp.GroundSourceHeatPumpBoiler`.
The borehole response needs the load history. Use ``analyze_dynamic`` for
a schedule. Calling ``step`` raises ``NotImplementedError``.

.. container:: reference-links

   :meth:`~tmhp.GroundSourceHeatPumpBoiler.analyze_steady`
   :meth:`~tmhp.GroundSourceHeatPumpBoiler.analyze_dynamic`
   :doc:`Result keys </results/result-keys>`

GroundSourceHeatPumpBoiler
==========================

.. automodule:: tmhp.ground_source_heat_pump_boiler
    :members:
    :undoc-members:
    :show-inheritance:

GSHPB_STC_preheat
=================

.. automodule:: tmhp.gshpb_stc_preheat
    :members:
    :undoc-members:
    :show-inheritance:

GSHPB_STC_tank
==============

.. automodule:: tmhp.gshpb_stc_tank
    :members:
    :undoc-members:
    :show-inheritance:

GSHPB_STC_ground
================

.. automodule:: tmhp.gshpb_stc_ground
    :members:
    :undoc-members:
    :show-inheritance:

GSHPB_STC_routed
================

.. automodule:: tmhp.gshpb_stc_routed
    :members:
    :undoc-members:
    :show-inheritance:

GSHPB_PV_ESS
============

.. automodule:: tmhp.gshpb_pv_ess
    :members:
    :undoc-members:
    :show-inheritance:

.. _api-gshpb-deprecated-arguments:

Deprecated arguments
====================

The :class:`~tmhp.GroundSourceHeatPumpBoiler` constructor still accepts these older names, each
with a ``DeprecationWarning``; pass the arguments under *Use instead*. The solar
and battery variants accept the older names in the same way.

.. deprecated-arguments:: GroundSourceHeatPumpBoiler
