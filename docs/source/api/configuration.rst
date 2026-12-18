=========================
Configuration and results
=========================

Use :mod:`tmhp.configuration` to group model inputs and read steady or
dynamic results. See :doc:`/tutorials/configuration-results` for a worked
example and :doc:`/concepts/result-keys` for the underlying fields.

.. container:: reference-links

   :func:`~tmhp.configuration.build_model`
   :func:`~tmhp.configuration.results`
   :class:`~tmhp.configuration.Performance`
   :class:`~tmhp.configuration.Cycle`
   :class:`~tmhp.configuration.TankResults`

Return types
============

``build_model`` returns an instance of the class you pass: pass
``AirSourceHeatPumpBoiler`` to get an ``AirSourceHeatPumpBoiler``.

``results`` gives each field the type of the result it reads. A steady
result dictionary gives a ``float``, and a dynamic result frame gives a
``pandas.Series`` with the frame's index. A field that the model does not
report is ``None``. The signatures below write these two types as type
variables.

Classes and functions
=====================

.. automodule:: tmhp.configuration
    :members:
    :show-inheritance:
