=========================
Results & troubleshooting
=========================

Start with one operating point or one row of a dynamic run. Check
``hp_is_on``, ``failure_reason`` and ``capacity_clamped`` together before
comparing heat rates or COP.

.. container:: next-steps

   **What does a column mean?** Look up its name, unit, sign and model
   in :doc:`/results/result-keys`. For energy in kWh, multiply the mean
   power of each step in watts by its duration in seconds, sum the
   products and divide by 3,600,000.

   **The compressor stayed off.** Look up the reason in
   :doc:`/results/failure-reasons`.
   A zero request can produce an off row with ``failure_reason == "none"``.
   A request below minimum speed can also leave the unit off.

   **The unit ran but delivered less than requested.** If
   ``capacity_clamped == "max"``, check ``capacity_binding`` against the
   :doc:`operating limits </results/operating-limits>`.
   A limit can reduce delivery even when ``failure_reason == "none"``.

   **The hot water ran short.** A boiler's dynamic run reports, per step,
   the heat the draw schedule asked for (``Q_dhw_request [W]``) and the part
   not delivered (``Q_dhw_unmet [W]``); see :doc:`/results/result-keys`. A
   run that left demand unmet ends with one ``tmhp.dhw.DHWUnmetWarning``.
   The totals of the run, with the unmet hot water in ``Q_dhw_unmet [kWh]``
   and the steps stopped or limited, are in ``df.attrs["operating_limits"]``;
   ``tmhp.summarize_operating_limits(df, dt_s)`` gives them for rows
   collected from ``step()`` (:ref:`operating-limit-warning`).

   **The simulation raised an exception.** Check the inputs:
   :doc:`/getting-started/minimal-input` lists what each model needs and the
   :doc:`/api/index` gives the units. A schedule needs one entry per step.
   Read :doc:`/concepts/scope-and-limits` for assumptions and supported conditions.

For a complete example, see :doc:`/tutorials/configuration-results`.

.. toctree::
   :maxdepth: 1
   :hidden:

   /results/result-keys
   /results/failure-reasons
   /results/operating-limits
