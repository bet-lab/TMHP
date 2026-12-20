==================
Host compatibility
==================

TMHP's FMUs and its EnergyPlus plugin run inside other programs: an FMI
importer, a Modelica tool, Simulink, EnergyPlus. Whether they work there is a
property of the host as much as of TMHP. The FMU embeds CPython and needs
the host machine's Python runtime (see :ref:`fmu-runtime-contract`), and each
host steps, logs and stops the FMU in its own way. This page defines how a
host is judged and records which hosts have been verified and how. To run a
host yourself, including the hosts the CI cannot run, see
:doc:`/contributing/host-tests`.

The protocol has one rule for every host. The host runs a common scenario
and writes its outputs to a CSV file. A comparator judges that file against
a reference that the same TMHP commit computes in-process, and the run
leaves a receipt.

Compatibility levels
====================

.. list-table::
   :header-rows: 1
   :widths: 8 20 72

   * - Level
     - Name
     - What passes
   * - L0
     - Static conformance
     - The artifact is in a form the host accepts: FMI version, interface
       type (Co-Simulation), a binary for the platform, a valid
       ``modelDescription.xml``. For EnergyPlus, the IDF objects and the
       Python ABI of the embedded interpreter.
   * - L1
     - Load and run
     - The host loads the artifact, initializes it with the scenario's
       parameters and runs the scenario to its end without an error.
   * - L2
     - Numerical equivalence
     - The host's outputs equal the same-commit reference within the
       comparator's tolerance (below).
   * - L3
     - Contract behaviour
     - The refusal contract of :ref:`fmu-invalid-inputs` is visible in the
       host (scenario S3), and L2 holds at other communication step sizes
       (scenarios S2-60 and S2-3600). A host passes L3 when S3's L3 and the
       L2 of both S2 runs pass.
   * - L4
     - Coupled system
     - Connected to another component of the host (a Modelica Buildings
       weather reader, an EnergyPlus plant loop), the signals arrive in the
       right units and the outputs still equal the reference computed from
       the inputs the host actually passed.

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

Host and path matrix
====================

.. list-table::
   :header-rows: 1
   :widths: 20 24 10 46

   * - Host
     - Path
     - Levels
     - Status
   * - `FMPy <https://github.com/CATIA-Systems/FMPy>`_ 0.3.29
     - FMI 2.0 and 3.0 Co-Simulation, Linux x86-64 and Windows x86-64
     - L0–L3
     - Verified on both platforms for both FMI versions: L0–L2 pass in all
       four scenarios, and L3 passes (the refusal in S3, both S2 step
       sizes). Every receipt records a largest difference of 0 from the
       same-machine reference. FMPy's recorder keeps no String variables,
       so ``failure_reason`` is not compared on this host.

       Checked on 2026-12-19 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__).
   * - `fmusim <https://github.com/modelica/fmusim>`__ 0.18.0, the
       Modelica Association's reference importer
     - FMI 2.0 and 3.0 Co-Simulation, Linux x86-64 and Windows x86-64
     - L0–L3
     - Verified on both platforms for both FMI versions: L0–L2 pass in all
       four scenarios, and L3 passes (the refusal in S3, both S2 step
       sizes). Every receipt records a largest difference of 0 from the
       same-machine reference.

       Checked on 2026-12-19 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__).
   * - `OpenModelica <https://openmodelica.org/>`_ 1.26.3 and its
       co-simulation host OMSimulator 2.1.3
     - FMI 2.0 Co-Simulation, Linux x86-64
     - L0–L3
     - Verified for FMI 2.0: L0–L2 pass in all four scenarios, and L3
       passes. OMSimulator writes its result file with 12 significant
       digits, so the receipts record a largest relative difference of
       about 3e-12. It does not record String signals, so
       ``failure_reason`` is not compared on this host. ``ref`` reaches the
       FMU only when it is set after ``oms_instantiate`` (see
       :ref:`compat-omsimulator`). OMSimulator 2.1.3
       refuses the FMI 3.0 archive ("Unsupported FMI version"); those
       receipts say ``blocked``. A crash at process exit after a complete
       run (1 of 1500 runs with the adapters' defaults) is noted in the
       receipt (see :ref:`compat-omsimulator`).

       Checked on 2026-12-19 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__).
   * - `Modelica Buildings Library
       <https://simulationresearch.lbl.gov/modelica/>`_ 14.0.0
     - TMHP FMU coupled to the Buildings weather reader in OMSimulator,
       Linux x86-64
     - L4
     - Verified over S1 with the Chicago TMY3 weather: the inputs the FMU
       received are in °C and as a fraction, the outputs equal the
       reference replayed on those inputs (L2; the run is read from
       OMSimulator's ``.mat`` result at full precision, and the receipt
       records a largest difference of 0), and the electric energy Modelica
       integrates equals the replayed reference within 1e-6 relative (L4).

       Checked on 2026-12-19 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__).
   * - `Simulink FMU block
       <https://www.mathworks.com/help/simulink/ref_extras/fmu.html>`_
     - FMI 2.0 and 3.0 Co-Simulation, Simulink R2026b Update 3, Linux
       x86-64
     - L0–L3
     - Verified for both FMI versions: L0–L2 pass in all four scenarios.
       The inputs reach the FMU bit for bit, and the outputs differ from
       the reference by up to 2.1e-10 relative (``E_cmp``); where that
       difference arises has not been traced. L3 passes for FMI 2.0. It
       fails for FMI 3.0: Simulink shows the FMU's refusal in S3 and runs
       on to the stop time (see :ref:`compat-simulink`).

       Checked on 2026-12-19 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__).
   * - EnergyPlus Python Plugin
     - ``PlantComponent:UserDefined`` (:doc:`energyplus-python`)
     - L0, L1, L2, L4
     - Verified with EnergyPlus 24.2.0, 25.2.0 and 26.2.0 (design-day
       smoke run): L0 and L1 pass. L2 passes: native TMHP repeats the
       solve the embedded interpreter used for the first call of each
       simulated hour (``[replay]`` lines of the plugin log) within the
       comparator's tolerance, and at least one
       of them is a converged, running cycle. L4 passes: the heat and
       electricity the plugin handed the loop follow natively from the
       inputs the plugin used (the capped load request, inlet
       temperature, flow and specific heat), every hour the plant ran
       has a sample, and over the day the heat across the TMHP component
       and the pump equals the heat the load takes out within 1 % (0.06 %
       measured). The design-day energy
       and peak power are printed, not compared with fixed values; the
       peak must lie between 0 and the model's nameplate electric input.

       Checked on 2026-12-19 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50432176863>`__).
   * - EnergyPlus FMU import
     - FMU import (``ExternalInterface``)
     - L0
     - Not supported. EnergyPlus imports FMI 1.0 FMUs only; TMHP ships
       FMI 2.0 and 3.0 FMUs. Use the Python Plugin instead.
   * - MATLAB ``pyenv``
     - ``py.tmhp`` called from MATLAB
     - L1, L2
     - Not tested; see :ref:`manual-hosts`.
   * - TRNSYS 18
     - Python-calling Types (Type 169, Type 3157)
     - L0
     - No TMHP adapter. TRNSYS has no official FMU import.
   * - Dymola
     - FMU import
     - L1, L2
     - Not tested; see :ref:`manual-hosts`.

Each verified status ends with the date of the CI run it was checked
against and a link to that run, whose job summaries and artifacts hold the
receipts. A pull request that changes what a status says checks it against
its own run and updates the date and the link.

The EnergyPlus plugin row runs in ``energyplus.yml`` (one job per
EnergyPlus release, each leaving a receipt). The FMPy, fmusim, OpenModelica,
Buildings and Simulink rows run in the ``Host compatibility`` workflow
(``compat.yml``): on
pull requests and ``main`` pushes that touch
``src/tmhp/integrations/``, ``tests/compat/``, the FMU build helper, the
workflow, ``pyproject.toml`` or ``uv.lock``, and every Monday so a new host
image or package release shows up. That workflow is informational, not a
required check. A failing job is a finding about a host, and its receipts
say which level failed or was blocked. The drivers still return failure
for each blocked or failed run. CI reports an expected limitation in
the job summary only for these Linux x86-64 results from FMI 3.0.

* OMSimulator 2.1.3 (``2.1.3~9-ge3a3aeb4-linux-notlm-debug``) refuses
  the FMI version in all four scenarios, blocking L0 through L3.
* Simulink R2026b Update 3 (``26.2.0.3476561``) passes L0 through L2 in
  S3. It logs the refusal at 10,800 s and preserves the refused step's
  outputs but continues to 21,600 s, failing L3.

CI retains the raw receipts and logs. A missing receipt, a different
failure, a changed build in those jobs or a recovery fails the check so
maintainers can review the evidence and retire obsolete expectations.
S3 runs separately from S1 and S2 except in the blocked OMSimulator
FMI 3.0 job. The remaining rows are manual.

Scenarios
=========

Every FMU host runs the same scenarios, defined in
``tests/compat/scenarios.py``. Inputs are piecewise constant over each
communication step: the row at time ``t`` holds the inputs of the step that
starts at ``t``. All scenarios set the parameters ``ref = "R1234yf"``,
``hp_capacity = 12000`` W, ``T_tank_w_init = 50`` °C and ``T_sur = 15`` °C.
None of them is the FMU's start value, so a host that does not pass a
parameter runs another model and fails L2.

.. list-table::
   :header-rows: 1
   :widths: 12 50 38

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
a wider tolerance. That value and the reason go into the matrix above as
that host's row; the comparator has no per-host exceptions.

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

``tmhp.commit`` is the commit the job checked out. In a pull request run
that is GitHub's merge of the pull request into its base, so
``tmhp.pull_request_head`` names the pull request's own head commit; it is
``null`` in other runs. ``verdict.extra_times_allowed`` says whether rows at
times the reference does not have were let through (``check
--allow-extra-times``). ``unrecorded_outputs`` names the outputs the host
cannot write to its result file; they are left out of the comparison. ``notes`` keeps what a driver
observed beyond the levels, such as a known host defect it excused (``check
--note``). A receipt is invalid if its
protocol is not ``tmhp-compat/1``, if a level is ``blocked`` without a
``blocked_reason``, if L2 says ``pass`` without a verdict that passed with no
failures, if ``unrecorded_outputs`` names something that is not an output, or
if ``notes`` is not a list of strings. The CI uploads the receipts as
artifacts and writes their summary table to the job summary, with the notes
and the first line of each blocked receipt's reason listed under it; the
summary refuses an invalid receipt. The status column above is edited by hand in a pull request, from
those receipts.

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
