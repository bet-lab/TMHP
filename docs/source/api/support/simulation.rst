==================
Simulation helpers
==================

Per-step state, energy / exergy helpers, and summary tables of a dynamic
run. The ``print_*`` functions of :mod:`tmhp.simulation_summary` print
their tables to stdout when you call them with a result frame; no model
calls them for you.

Per-step dynamic context
========================

.. automodule:: tmhp.dynamic_context
    :members:
    :no-undoc-members:
    :show-inheritance:

Energy & exergy helpers
=======================

For the source of a re-exported function, see its defining module under
:mod:`tmhp.thermodynamics`, :mod:`tmhp.cop`, :mod:`tmhp.g_function`,
:mod:`tmhp.hx_fan`, :mod:`tmhp.heat_exchanger` or :mod:`tmhp.uv_treatment`.

.. automodule:: tmhp.enex_functions
    :members:
    :undoc-members:
    :show-inheritance:

A request without an operating point
====================================

.. automodule:: tmhp.min_capacity
    :members:
    :undoc-members:
    :show-inheritance:

Frost and defrost of an outdoor coil
====================================

.. automodule:: tmhp.defrost
    :members:
    :undoc-members:
    :show-inheritance:

Operating-limit warnings and summaries
======================================

.. automodule:: tmhp.operating_limits
    :members:
    :undoc-members:
    :show-inheritance:

Standard conditions: ``operating_range()``
==========================================

.. automodule:: tmhp.standard_conditions
    :members:
    :undoc-members:
    :show-inheritance:

Simulation summary tables
=========================

.. automodule:: tmhp.simulation_summary
    :members:
    :undoc-members:
    :show-inheritance:
