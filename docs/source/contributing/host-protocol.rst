==================
Host test protocol
==================

One rule judges every FMU host. The host runs a common scenario and writes its
outputs to a CSV file; a comparator checks that file against a reference the
same TMHP commit computes in Python on the same machine; and the run leaves a
receipt with the levels of :doc:`/integrations/compatibility`. The EnergyPlus
plugin has a run of its own (:ref:`below <host-protocol-energyplus>`).
:doc:`host-tests` gives the commands and describes the job of each host.

.. drawing:: host-protocol
   :alt: A scenario gives the inputs of every step to two runs: the host program runs the FMU, and Python on the same commit runs the class inside the FMU. The comparator checks the outputs of the host against the reference within 1e-9 and writes the receipt with the levels L0 to L4.

Scenarios
=========

The scenarios are defined in ``tests/compat/scenarios.py``. Inputs are
piecewise constant over each communication step: the row at time ``t`` holds the
inputs of the step that starts at ``t``. All scenarios set the parameters
``ref = "R1234yf"``, ``hp_capacity = 12000`` W, ``T_tank_w_init = 50`` °C and
``T_sur = 15`` °C. None of them is the FMU's start value, so a host that does
not pass a parameter runs another model and fails L2.

.. list-table::
   :header-rows: 1
   :widths: 14 49 37
   :class: stack-narrow stack-term

   * - Scenario
     - Inputs
     - What it exercises
   * - S1
     - 48 h at 900 s steps. Outdoor air
       ``T0 = 2.5 + 7.5 sin(2π (h − 9) / 24)`` °C (−5 to 10 °C),
       ``RH_out = 0.8 + 0.15 sin(2π (h − 3) / 24)`` (0.65 to 0.95), a
       hot-water draw of 5e-5 m³/s in the hour around 07:00 and 20:00,
       mains water at 10 °C; ``h`` is the clock hour.
     - On and off switching, the frost correction and idle steps (L1, L2).
   * - S2-60, S2-3600
     - 04:00 to 10:00 of the S1 day at 60 s and at 3600 s steps.
     - L2 at other step sizes (L3). The window holds the 07:00 draw, so the
       heat pump runs at both step sizes; 00:00 to 06:00 holds no draw.
   * - S3
     - The first 6 h of S1 with ``RH_out = 1.5`` in the step that starts at
       10800 s.
     - The refusal contract (L3). FMI 2.0 answers ``fmi2Discard`` and the
       importer ends the run (``fmi2Terminated``); FMI 3.0 answers
       ``fmi3Discard``. Outputs up to 10800 s must still pass L2.

A host passes L3 when S3's L3 and the L2 of both S2 runs pass.

Oracle and tolerances
=====================

The reference is computed in the host job, from the same commit, by the
class the FMU wraps (``TmhpAshpbSlave`` or ``TmhpAshpbFmi3Slave``) running in
the job's own Python process. Its rows are the outputs right after
initialization (``t = 0``) and at the end of every step. No fixed baseline
is stored in the repository, so a change to the model physics never needs a
baseline update here. The host and the reference run the same model code;
what differs is the process that loads it.

The reference runs on the host's machine because the platforms differ in the
last digits: the fmusim outputs on Linux and on Windows differ by up to
1.7e-10 relative (``E_cmp``), while each equals its own machine's reference
exactly.

When a host computes some inputs itself (a weather reader in L4), the
reference replays the inputs the host recorded instead of the scenario's.
That separates a host's interpolation or unit conversion from TMHP's
outputs. The inputs themselves are checked separately, so a temperature
passed in kelvin instead of °C is caught as an input error.

The comparator (``tests/compat/compare.py``) applies these rules:

- Real outputs (``E_cmp``, ``E_tot``, ``Q_ref_tank``, ``cop_sys``,
  ``T_tank_w``) pass when ``|host − reference| ≤ atol + rtol · |reference|``
  with ``rtol = 1e-9`` and ``atol = 1e-9``, the tolerance of the FMU adapter
  tests.
- Booleans (``hp_is_on``, ``converged``) and the string ``failure_reason``
  must be equal. ``0``/``1``, ``0.0``/``1.0`` and ``true``/``false`` in any
  case read as the same Booleans. Spaces around a value or a header do not
  count, so a CSV written with ``", "`` between its cells reads the same.
- Rows are aligned by time within 1e-6 s. A ``t = 0`` row is optional. When
  a host writes several rows at one time (event iterations), the last one
  counts.
- A missing column, a missing or extra time, and a non-finite value are
  separate failure kinds, each reported with its first time.

The receipt's ``max_error`` gives, per real output, the largest absolute
error and the largest relative error ``|host − reference| / max(|reference|,
atol / rtol)``. Below ``|reference| = 1`` the relative error is therefore
the absolute error, so an output that is zero while the heat pump is off
does not turn the ratio into infinity.

A host that passes values at a lower precision than this tolerance needs
a wider tolerance. That value and the reason go into the host's note in
:doc:`/integrations/compatibility`; the comparator has no per-host exceptions.

.. _host-protocol-energyplus:

The EnergyPlus run
==================

Each EnergyPlus release runs the design day of the
:ref:`sample plant <ep-sample-idf>`.

- L0 passes when the interpreter inside EnergyPlus imported the plugin and the
  plugin found its EnergyPlus handles.
- L1 passes when EnergyPlus finished the design day with no warning and no
  error.
- L2 passes when native TMHP repeats, within the comparator's tolerance, the
  solve the embedded interpreter used for the first call of each simulated hour
  (the ``[replay]`` lines of the plugin log), and at least one of them is a
  converged, running cycle.
- L4 passes when the heat and electricity the plugin handed the loop follow
  natively from the inputs the plugin used (the capped load request, inlet
  temperature, flow and specific heat), every hour the plant ran has a sample,
  the model saw the design day's humidity, the hourly electricity reaches
  EnergyPlus's meters, and over the day the heat across the TMHP component and
  the pump equals the heat the load takes out within 1 %.

The design-day energy and peak power are printed, not compared with fixed
values; the peak must lie between 0 and the model's nameplate electric input.

Receipts
========

Every host run writes one JSON receipt. Its ``protocol`` field is
``tmhp-compat/1``:

.. code-block:: json

   {
     "protocol": "tmhp-compat/1",
     "host": {"os": "linux", "arch": "x86_64", "name": "fmusim", "version": "0.18.0"},
     "path": "fmi2-cs",
     "tmhp": {"commit": "<commit>", "version": "0.1.0", "pull_request_head": null},
     "artifact": {"file": "TmhpAshpbSlave.fmu", "sha256": "<hex>", "fmiVersion": "2.0"},
     "python_runtime": "3.12.3",
     "scenario": "S1",
     "levels": {"L0": "pass", "L1": "pass", "L2": "pass", "L3": "n/a", "L4": "n/a"},
     "max_error": {"E_tot": {"abs": 4.5e-13, "rel": 1.4e-16}},
     "blocked_reason": null,
     "unrecorded_outputs": [],
     "notes": [],
     "run": "https://github.com/bet-lab/TMHP/actions/runs/<id>",
     "verdict": {"passed": true, "extra_times_allowed": false, "failures": []}
   }

Each level of each run is ``pass``, ``fail``, ``blocked`` (the host cannot
run that level; the receipt gives the evidence) or ``n/a``. A level that was
not run is never reported as ``pass``. A host that could not be installed or
started (a download or package install that failed, a program that prints no
version) leaves a receipt per scenario with every level it would have judged
``blocked``, the reason and the end of the setup log, and its job fails.
A Simulink scenario that MATLAB never reached (no trace of the run: no
start marker, which the run writes first, no status, no result and no
command-window output, as when MATLAB does not start for a licence or setup
failure) gets the same blocked receipt; one MATLAB started and died in fails.

``tmhp.commit`` is the commit the job checked out. In a pull request run
that is GitHub's merge of the pull request into its base, so
``tmhp.pull_request_head`` names the pull request's own head commit; it is
``null`` in other runs. ``verdict.extra_times_allowed`` says whether rows at
times the reference does not have were let through (``check
--allow-extra-times``). ``unrecorded_outputs`` names the outputs the host
cannot write to its result file; they are left out of the comparison. ``notes``
keeps what a driver observed beyond the levels, such as a known host defect it
excused (``check --note``).

A receipt is invalid if its protocol is not ``tmhp-compat/1``, if a level is
``blocked`` without a ``blocked_reason``, if L2 says ``pass`` without a verdict
that passed with no failures, if ``unrecorded_outputs`` names something that is
not an output, or if ``notes`` is not a list of strings. The CI uploads the
receipts as artifacts and writes their summary table to the job summary, with
the notes and the first line of each blocked receipt's reason listed under it;
the summary refuses an invalid receipt.

References
==========

- FMI Cross-Check rules, the model this protocol follows:
  `modelica/fmi-cross-check <https://github.com/modelica/fmi-cross-check>`_.
- fmusim, the Modelica Association's reference importer:
  `modelica/fmusim <https://github.com/modelica/fmusim>`_.
- PythonFMU's note on loading ``libpython`` in non-Python hosts:
  `NTNU-IHB/PythonFMU <https://github.com/NTNU-IHB/PythonFMU>`_.
- TRNSYS and FMI: `IEA EBC Annex 60 final report, Activity 1.2
  <https://simulationresearch.lbl.gov/iea-annex60/finalReport/activity_1_2.html>`_;
  the FMI++ TRNSYS FMU Export Utility, `fmipp/trnsys-fmu
  <https://github.com/fmipp/trnsys-fmu>`_; Type 3157,
  `Zenodo 6523104 <https://zenodo.org/records/6523104>`_.
- EnergyPlus FMU import accepts FMI 1.0 only:
  ``ExternalInterface:FunctionalMockupUnitImport`` in the
  `EnergyPlus source <https://github.com/NatLabRockies/EnergyPlus>`_
  (``src/EnergyPlus/ExternalInterface.cc``).
