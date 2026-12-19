==========
Subsystems
==========

Composable subsystems that the ``*_stc_*`` and ``*_pv_ess`` model
variants plug onto the core cycle, tank backends, plus the
UV-treatment subsystem.

The ``stc``, ``pv`` and ``uv`` arguments of the three heat-pump boilers
take an object with the ``step`` and ``assemble_results`` methods of
:class:`tmhp.dynamic_context.Subsystem`, which says what a step gives the
subsystem and what it returns: its electric power, added to the tank
water as heat, any other heat into the tank water, and the mains
temperature where it preheats the water. :class:`~tmhp.subsystems.UVLamp`
follows it. :class:`~tmhp.subsystems.SolarThermalCollector` and
:class:`~tmhp.subsystems.PhotovoltaicSystem` do not: a boiler given one
raises ``TypeError``, and the ``*_stc_*`` and ``*_pv_ess`` variants
couple them instead.

Solar thermal collector
=======================

.. autoclass:: tmhp.subsystems.SolarThermalCollector
    :members:
    :show-inheritance:

Photovoltaic system
===================

.. autoclass:: tmhp.subsystems.PhotovoltaicSystem
    :members:
    :show-inheritance:

Energy storage system
=====================

.. autoclass:: tmhp.subsystems.EnergyStorageSystem
    :members:
    :show-inheritance:

UV lamp
=======

.. autoclass:: tmhp.subsystems.UVLamp
    :members:
    :show-inheritance:

UV treatment
============

.. automodule:: tmhp.uv_treatment
    :members:
    :undoc-members:
    :show-inheritance:

Stratified tank
===============

.. automodule:: tmhp.stratified_tank
    :members:
    :undoc-members:
    :show-inheritance:

Hybrid stratified tank
======================

.. automodule:: tmhp.hybrid_tank
    :members:
    :undoc-members:
    :show-inheritance:
