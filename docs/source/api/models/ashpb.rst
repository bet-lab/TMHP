.. The page's title before it was shortened: saved links to it keep working.

.. _air-source-boiler-api-ashpb:

=========
ASHPB API
=========

For a worked example, see the :doc:`ASHPB guide </models/ashpb>`.
The solar and battery variants inherit the simulation methods of
:class:`~tmhp.AirSourceHeatPumpBoiler`.

.. container:: reference-links

   :meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady`
   :meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_dynamic`
   :meth:`~tmhp.AirSourceHeatPumpBoiler.step`
   :doc:`Result keys </results/result-keys>`

AirSourceHeatPumpBoiler
=======================

.. automodule:: tmhp.air_source_heat_pump_boiler
    :members:
    :undoc-members:
    :show-inheritance:

ASHPB_STC_preheat
=================

.. automodule:: tmhp.ashpb_stc_preheat
    :members:
    :undoc-members:
    :show-inheritance:

ASHPB_STC_tank
==============

.. automodule:: tmhp.ashpb_stc_tank
    :members:
    :undoc-members:
    :show-inheritance:

ASHPB_PV_ESS
============

.. automodule:: tmhp.ashpb_pv_ess
    :members:
    :undoc-members:
    :show-inheritance:

Deprecated arguments
====================

The :class:`~tmhp.AirSourceHeatPumpBoiler` constructor still accepts these older names, each
with a ``DeprecationWarning``; pass the arguments under *Use instead*. The solar
and battery variants accept the older names in the same way.

.. deprecated-arguments:: AirSourceHeatPumpBoiler
