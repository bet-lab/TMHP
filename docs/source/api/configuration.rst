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

Reading the type signatures
===========================

.. py:data:: tmhp.configuration._Model

   The model type passed to ``build_model``. Pass ``AirSourceHeatPumpBoiler``
   to get an instance of that class.

.. py:data:: tmhp.configuration._Value

   The type of each result field. A steady point gives a ``float``, and
   a dynamic run gives a ``pandas.Series`` with the original index. A field
   that the selected model does not report is ``None``.

Classes and functions
=====================

.. automodule:: tmhp.configuration
    :members:
    :show-inheritance:
