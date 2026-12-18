=========================
Results & troubleshooting
=========================

Start with one operating point or one row of a dynamic run. Check
``hp_is_on``, ``failure_reason`` and ``capacity_clamped`` together before
comparing heat rates or COP.

.. container:: next-steps

   **What does a column mean?** Look up its name, unit, sign and model
   in :doc:`/concepts/result-keys`. For energy in kWh, multiply the mean
   power of each step in watts by its duration in seconds, sum the
   products and divide by 3,600,000.

   **The compressor stayed off.** Use the
   :doc:`failure reason lookup </concepts/failure-reason-semantics>`.
   A zero request can produce an off row with ``failure_reason == "none"``.
   A request below minimum speed can also leave the unit off.

   **The unit ran but delivered less than requested.** If
   ``capacity_clamped == "max"``, check ``capacity_binding`` against the
   :doc:`operating limits </developer/reference-operating-limits>`.
   A limit can reduce delivery even when ``failure_reason == "none"``.

   **The simulation raised an exception.** Check the
   :doc:`model inputs </getting-started/minimal-input>` and the units in the
   :doc:`API reference </api/index>`. A schedule needs one entry per step.
   Read :doc:`/concepts/scope-and-limits` for assumptions and supported conditions.

For a complete example, see :doc:`/tutorials/configuration-results`.

.. toctree::
   :maxdepth: 1
   :hidden:

   /concepts/result-keys
   Failure reasons </concepts/failure-reason-semantics>
   /developer/reference-operating-limits
