=====================
Compatibility testing
=====================

TMHP's FMUs and its EnergyPlus plugin run inside other programs: an FMI
importer, a Modelica tool, Simulink, EnergyPlus. Whether they work there is a
property of the host as much as of TMHP. The FMU embeds CPython and needs
the host machine's Python runtime (see :ref:`fmu-runtime-contract`), and each
host steps, logs and stops the FMU in its own way. This page defines how a
host is judged, records which hosts have been verified and how, and gives the
procedure for hosts that the CI cannot run.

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

       Checked on 2026-12-17 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50089056582>`__).
   * - `fmusim <https://github.com/modelica/fmusim>`__ 0.18.0, the
       Modelica Association's reference importer
     - FMI 2.0 and 3.0 Co-Simulation, Linux x86-64 and Windows x86-64
     - L0–L3
     - Verified on both platforms for both FMI versions: L0–L2 pass in all
       four scenarios, and L3 passes (the refusal in S3, both S2 step
       sizes). Every receipt records a largest difference of 0 from the
       same-machine reference.

       Checked on 2026-12-17 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50089056582>`__).
   * - `OpenModelica <https://openmodelica.org/>`_ 1.26.3 and its
       co-simulation host OMSimulator 2.1.3
     - FMI 2.0 Co-Simulation, Linux x86-64
     - L0–L3
     - Verified for FMI 2.0: L0–L2 pass in all four scenarios, and L3
       passes. OMSimulator writes its result file with 12 significant
       digits, so the receipts record a largest relative difference of
       about 3e-12. It does not record String signals, so
       ``failure_reason`` is not compared on this host. ``ref`` reaches the
       FMU only when it is set after ``oms_instantiate`` (see Running
       OMSimulator). OMSimulator 2.1.3
       refuses the FMI 3.0 archive ("Unsupported FMI version"); those
       receipts say ``blocked``. A crash at process exit after a complete
       run (1 of 1500 runs with the adapters' defaults) is noted in the
       receipt (see Running OMSimulator).

       Checked on 2026-12-18 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50200191647>`__).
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

       Checked on 2026-12-17 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50089056582>`__).
   * - `Simulink FMU block
       <https://www.mathworks.com/help/simulink/ref_extras/fmu.html>`_
     - FMI 2.0 and 3.0 Co-Simulation, Simulink R2026b Update 3, Linux
       x86-64
     - L0–L3
     - Verified for both FMI versions: L0–L2 pass in all four scenarios.
       The inputs reach the FMU bit for bit, and the outputs differ from
       the reference by up to 2.6e-10 relative (``E_cmp``); where that
       difference arises has not been traced. L3 passes for FMI 2.0. It
       fails for FMI 3.0: Simulink shows the FMU's refusal in S3 and runs
       on to the stop time (see Running Simulink).

       Checked on 2026-12-17 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50089056582>`__).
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

       Checked on 2026-12-17 (`CI run <https://github.com/bet-lab/TMHP/actions/runs/50096301640>`__).
   * - EnergyPlus FMU import
     - FMU import (``ExternalInterface``)
     - L0
     - Not supported. EnergyPlus imports FMI 1.0 FMUs only; TMHP ships
       FMI 2.0 and 3.0 FMUs. Use the Python Plugin instead.
   * - MATLAB ``pyenv``
     - ``py.tmhp`` called from MATLAB
     - L1, L2
     - Not tested; manual procedure below.
   * - TRNSYS 18
     - Python-calling Types (Type 169, Type 3157)
     - L0
     - No TMHP adapter. TRNSYS has no official FMU import.
   * - Dymola
     - FMU import
     - L1, L2
     - Not tested; manual procedure below.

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
say which level failed or was blocked. Two jobs are red by design: the
Simulink FMI 3.0 S3 job fails L3 until Simulink ends the run on a refused
step, and the OMSimulator FMI 3.0 job is blocked until OMSimulator loads
FMI 3.0. So that they never hide a new failure, each FMI version of
Simulink and the FMI 2.0 OMSimulator runs put S3 in a job of its own, apart
from S1 and both S2 runs. The OMSimulator FMI 3.0 job keeps all four
scenarios together, as every one of them is blocked. Any other red job is a
regression. The remaining rows are manual.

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

Running the tests
=================

The comparator, scenarios and receipts are tested by the ordinary test
suite. To run a host locally, install the environment with the FMU builders
and use the protocol's command line:

.. code-block:: bash

   uv sync --locked --extra integrations
   uv run python -m tests.compat inputs --scenario S1 --out in-S1.csv
   uv run python -m tests.compat reference --scenario S1 --fmi fmi2 --out reference-S1.csv
   # ... run the host with in-S1.csv, write its outputs to host.csv ...
   uv run python -m tests.compat check --scenario S1 --fmi fmi2 --host-csv host.csv \
       --host <name> --host-version <version> --path fmi2-cs --receipt receipt.json

``check`` exits with 0 when L2 passes and 1 when it does not, and writes the
receipt in both cases, replacing any receipt already at that path. A host
table it cannot read (empty, malformed, without a ``time`` column, with two
columns of one name, or with a time that is not a finite number) fails L2
with an ``unreadable`` failure. ``--column-map map.json`` renames the host's columns
(``{"m.root.fmu.E_tot": "E_tot", ...}``). ``--unrecorded NAME`` leaves an
output the host cannot record out of the comparison and names it in the
receipt. ``--allow-extra-times`` lets rows at times the reference does not
have pass, such as the row OMSimulator and Simulink write at the end of S3's
refused step (11700 s), and records that in the receipt; without it they fail
as ``extra_times``. ``--replay-inputs inputs.csv`` computes the reference on the inputs
the host delivered (``time`` and the four inputs, one row per step) instead
of the scenario's. A replay table that is off the scenario's grid, lacks an
input or names one twice, holds a value that is not a finite number, gives a
step the model runs a value it rejects (a water temperature in kelvin), or
makes the model refuse a step the scenario does not refuse (or keeps it from
refusing the one it does) fails L2 with an ``invalid_replay`` failure; a
host table that cannot be read is named first. ``python -m tests.compat
summary receipt-*.json`` prints the table the CI shows.

.. _compat-fmusim:

Running fmusim
--------------

The fmusim job is ``tests/compat/hosts/fmusim/run.py``. It builds the FMU,
runs ``fmusim validate`` (L0) and then:

.. code-block:: bash

   fmusim simulate --interface-type cs --start-time 0 --stop-time 172800 \
       --output-interval 900 --log-fmi-calls --log-file out.fmi.log \
       --input-file in-S1.csv --output-file out.csv \
       --start-value ref=R1234yf --start-value hp_capacity=12000 \
       --start-value T_tank_w_init=50 --start-value T_sur=15 TmhpAshpbSlave.fmu

A process that has no Python loaded needs help to load the FMU's embedded
interpreter:

- **Linux.** The export library of PythonFMU does not list ``libpython``
  among its dependencies. The PythonFMU3 1.x library opens it itself
  (``PYTHONFMU_PYTHON_LIBRARY``, then the path recorded at build time in
  ``resources/pythonfmu_libpython.txt``, then common names) unless the
  process already has one. Preload it for the FMI 2.0 FMU; a preload also
  decides which Python the FMI 3.0 FMU runs, so preload the ``libpython`` of
  the Python whose packages ``PYTHONPATH`` names. Point the embedded
  interpreter at TMHP and its packages:
  ``LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libpython3.12.so.1.0``
  ``PYTHONPATH=<checkout>/src:<venv>/lib/python3.12/site-packages``. The
  path of ``libpython`` is ``sysconfig.get_config_var("LIBDIR")`` joined with
  ``INSTSONAME``.
- **Windows.** The export library links ``python3.dll``. fmusim does not
  search ``PATH`` for it, so copy ``python3.dll`` and ``python312.dll`` from
  the Python installation next to ``fmusim.exe``, and set ``PYTHONPATH`` as
  above.

Do not pass ``--logging-on`` to fmusim 0.18.0 with the FMI 2.0 FMU. When the
FMU logs a refused step, fmusim crashes (segmentation fault on Linux,
access violation on Windows). Accepted steps log nothing, so only S3 is
affected. The job reads the refusal from the FMI call log
(``--log-fmi-calls``). L3 passes when the log holds one step of 900 s at
every communication point from 0 to 9900 s, each returning OK, then the
step at 10800 s discarded, and no step after it. FMI 2.0 then
shows ``fmi2GetBooleanStatus(s=fmi2Terminated, value=1) -> fmi2OK``, and
fmusim exits with 0. FMI 3.0 shows ``fmi3DoStep(...) -> fmi3Discard`` as the
last step, and fmusim exits with 1. The job deletes the outputs, call log and
receipt of an earlier run before it starts, and builds the FMU again when a
``tmhp`` source file, the builder version or the platform changed.

Running FMPy
------------

The FMPy job is ``tests/compat/hosts/fmpy/run.py``. FMPy loads the FMU into
the driver's own Python process, so the embedded interpreter needs no
preload. L0 is ``fmpy.validation.validate_fmu``. Each scenario then runs in a
process of its own through ``fmpy.simulate_fmu`` in co-simulation, with the
scenario's step as output interval, its inputs as a table and its parameters
as start values. FMPy sets each input at the start of a step, where the
table holds the value exactly. The driver extracts the archive and creates
the FMU instance itself, so both are released however the run ends. L1
needs the recorded outputs to reach the stop time, or in S3 the refusal
that L3 accepts.

FMPy ends a refused step differently for the two FMI versions. With FMI 2.0
it asks ``fmi2Terminated``, gets 1, records the outputs once more at the
last successful time (10800 s in S3) and returns. With FMI 3.0
``simulate_fmu`` raises on ``fmi3Discard``; the driver keeps the rows recorded
so far and reads the outputs once more. L3 passes when FMPy's FMI call log
shows the same steps as fmusim's (one accepted step of 900 s at every
communication point before 10800 s, the step at 10800 s discarded and no
step after it), for FMI 2.0 also the ``fmi2Terminated`` query answered 1,
and when every recorded output read after the refusal equals its value at
10800 s. The
job writes the call log next to the outputs.

.. _compat-omsimulator:

Running OMSimulator
-------------------

OpenModelica's ``importFMU`` imports FMI 2.0 Model Exchange FMUs only, so
the OpenModelica job runs the Co-Simulation FMU in OMSimulator, the
co-simulation host that the ``openmodelica/openmodelica:v1.26.3-minimal``
image installs as the ``omsimulator`` package, pinned to ``1.26.3-1``, the
build in the image's OpenModelica 1.26.3 repository. The job is
``tests/compat/hosts/openmodelica/run.py``. It writes a Lua script
(``simulate.lua.in``) that puts the FMU and the scenario table into a weakly
coupled system on the scenario's grid, sets the four parameters after
``oms_instantiate`` and runs ``OMSimulator script.lua``. On Linux the FMU
needs the same ``LD_PRELOAD`` and ``PYTHONPATH`` as under fmusim.

Set the parameters after ``oms_instantiate``. OMSimulator 2.1.3 returns OK
for ``oms_setString`` on ``ref`` before ``oms_instantiate`` but leaves the
FMU at its start value ``R290``, while the numeric parameters reach the FMU
either way. Set after ``oms_instantiate``, ``ref`` reaches it.

OMSimulator interpolates a table linearly between its rows and refuses a
time past the last row. The inputs change only at communication points,
where the table holds its rows exactly, and the job repeats the last row at
the stop time. The result file has one row at ``t = 0`` and two or more at
each later time; the last one holds the inputs of the step that starts there
and counts in the comparison. Every call of the script prints its status,
and the script stops at the first call that does not return OK. L1 passes
when OMSimulator wrote results, every call of the script printed OK and the
process exited with 0.

With the TMHP FMU loaded, OMSimulator 2.1.3 can die with SIGSEGV or SIGABRT at
process exit, after every call returned OK and the result file was closed
(`issue #315 <https://github.com/bet-lab/TMHP/issues/315>`_). The counts
below come from S2-3600 run with ``ref`` set to ``R290``, the value the
scenarios set at the time. PythonFMU finalizes Python from an exit handler.
In that teardown scipy's ``_uarray`` extension frees its exception type while a dictionary still refers to it, and
the write into the freed block caused a SIGSEGV in 16 of 360 runs of S2-3600;
the FMU adapters hold one reference to that type that is never released,
and about 5000 runs with it had no SIGSEGV. The SIGABRT comes later in the
exit, when glibc finds the heap corrupted as a library's destructor frees
memory: with that reference 9 of 1980 runs aborted, and all 7 whose stack was
recorded did so while numpy's OpenBLAS joined its worker threads. Run as an
FMU, the adapters set ``OPENBLAS_NUM_THREADS=1`` before numpy loads unless
the environment already sets it, since the FMU's scalar solves do not use BLAS
threads. With that default 1 of 1500 runs aborted, in libgfortran's
destructor; with the variable set in the environment instead, 0 of 1500. What
corrupts the heap is not known.
L1 counts such an exit as clean only when the signal is SIGSEGV or
SIGABRT and every call of the script, ``oms_delete`` included, printed OK; the
receipt then carries a note naming the crash. Another signal, a crash before
that, a non-zero exit code or a missing result file still fails L1, and L2
compares every value either way.

On ``fmi2Discard`` OMSimulator 2.1.3 logs ``fmi2_doStep discarded``, ends the
run at the end of the refused step and reports success. It still writes rows
at that time (11700 s in S3). The reference ends at the refusal, so L2
compares the rows up to 10800 s. L3 passes when the discard is logged, the
run ends within the refused step, and the rows after 10800 s repeat the
outputs of 10800 s: the refused step left the outputs unchanged. L0 passes
when OMSimulator loads the archive without a complaint about its
``modelDescription.xml``. A refused archive gives ``blocked`` receipts and
fails the job, so the OMSimulator FMI 3.0 job is red while OMSimulator
cannot load FMI 3.0.

Coupling with Modelica Buildings
--------------------------------

The Buildings job exports
``tests/compat/hosts/openmodelica/TmhpBuildingsWeather.mo`` with omc as an
FMI 2.0 Co-Simulation FMU (``export_weather.mos``, Buildings 14.0.0, which
states it was tested with OpenModelica 1.26.3). The model reads the Chicago
O'Hare TMY3 file that ships with Buildings through
``Buildings.BoundaryConditions.WeatherData.ReaderTMY3``, converts the
dry-bulb temperature from kelvin to °C for ``T0``, passes the relative
humidity as ``RH_out``, and integrates the FMU's ``E_tot`` [W] into
``E_el`` [J]. OMSimulator runs it with the TMHP FMU on the grid of S1
(``coupled.lua.in``, started by ``run.py --buildings``); the hot-water draw
and the mains temperature still come from the S1 table.

- OMSimulator writes this run's result as a ``.mat`` file (OpenModelica's
  MAT v4 layout), which keeps every value as a double; its CSV writer rounds
  to 12 significant digits. The driver decodes the ``.mat`` into
  ``<stem>.csv`` with every value written in full, and the steps below read
  that file. With the CSV result the replayed reference differed from the
  outputs by up to 1.2e-10 relative, because the inputs it was replayed on
  were rounded.
- The inputs the FMU received are read from the decoded result, one row per
  step. They must lie within −60 to 60 °C (``T0``) and 0 to 1.1
  (``RH_out``), so a temperature passed in kelvin or a humidity in percent
  fails.
- L2 compares the outputs with the reference replayed on those inputs
  (``check --replay-inputs``).
- L4 also needs ``E_el`` at the stop time to equal ``step · Σ E_tot`` of the
  replayed reference within 1e-6 relative. During each step the integrator
  sees the ``E_tot`` the FMU reported at the start of the step, so the sum
  leaves out the last row.

.. _compat-simulink:

Running Simulink
----------------

MATLAB is licensed on a public repository's CI only inside the
``matlab-actions/run-command`` steps, so the Simulink job
(``tests/compat/hosts/simulink/run.py``) has three parts. ``run.py prepare``
builds the FMU and writes, per scenario, the inputs as raw float64 rows and
the MATLAB command that runs them. Each scenario then runs in a MATLAB
session of its own, and ``run.py judge`` turns each run into a receipt. One
session runs one scenario because PythonFMU finalizes the embedded Python
when Simulink unloads the FMU after a simulation, and a second simulation in
the same session crashes MATLAB in ``fmi2Instantiate``.

``run_scenario.m`` builds the model in code: a ``From Workspace`` block per
input without interpolation, the FMU block in co-simulation mode with the
scenario's step as its sample time, a fixed-step discrete solver, and a root
outport for every input and output, so the result file holds the inputs the
block received next to its outputs. The inputs enter the model workspace as
doubles read from the binary file: ``readmatrix`` reads some decimals back
one unit in the last place off. The four parameters are set as block
parameters and read back into the run's status file. The FMU's debug log
goes to the MATLAB command window, which the script keeps in a log file.

On Linux MATLAB needs three variables to start the FMU's embedded Python:
``PYTHONPATH`` as under fmusim; ``PYTHONHOME`` set to the interpreter's
prefix, because MATLAB is not a Python executable from which the library
could find the standard library; and ``LD_PRELOAD`` with ``libpython``.
MATLAB holds its own HDF5 library in the process, so the FMU must not load
h5py, whose HDF5 symbols would resolve to that older library. ``import tmhp``
does not load pvlib, which loads h5py: the irradiance functions of
``tmhp.weather`` import it when a calculation needs it, and the FMU calls none
of them.

L0 passes when the block took the archive and shows one port per input and
per output. L1 passes when the block reads back each of the four parameters
as the script set it, ``sim`` completed without an error and the script
finished writing the results (it writes them to a side file and moves it
into place, so a write that fails leaves none). A run that ended with an
error fails L1 even in S3, because the rows cannot tell whether the error
came in the refused step or in a later one.

On the refused step Simulink R2026b Update 3 shows the FMU's message
(``[status:fmi2Discard] doStep at t = 10800.0 s rejected: ...``). With
FMI 2.0 it then sets ``fmi2Terminated``, says so in a line of its own
(``... returns 'fmi2Discard' during a step started from '10800'``) and
ends the run after the current step: the result file ends with a row at
11700 s that repeats the outputs of 10800 s. With FMI 3.0 it shows the same
message for ``fmi3Discard`` and runs on to the stop time, although an
importer that does not repeat the step must end the run
(:ref:`fmu-invalid-inputs`). L3 passes when the results were written whole,
the log shows the FMU's refusal, every line of the log that mentions a
discard is, as a whole, one of these two lines and names only the run's FMI
version and 10800 s, the results end within the refused step, and every row
after 10800 s repeats the outputs of 10800 s. L2 compares the rows up to
10800 s, so the FMI 3.0 run fails L3 only.

Manual hosts
============

TRNSYS, Dymola and MATLAB's ``pyenv`` cannot run in the public CI: they need
a license or an interface the free CI license excludes. Their results use the
same scenarios and the same ``check`` command, with ``--run "<who>, <date>"``
in place of a CI URL.

**TRNSYS.** TRNSYS 18 has no official FMI import; the IEA EBC Annex 60 final
report lists it as a tool without FMI support, and FMU import exists only as
research demonstrations. Python code enters TRNSYS through the standard
Type 169 or through Type 3157, a CFFI-based Type that can import external
packages such as NumPy. TMHP ships no Type adapter yet, so TRNSYS is judged at
L0 only. A TRNSYS 17 model can also go the other way: the FMI++ TRNSYS FMU
Export Utility (Type 6139) exports it as an FMU that an FMI master then runs
next to the TMHP FMU.

**Dymola.** Import ``TmhpAshpbSlave.fmu`` as a Co-Simulation FMU, set the
four parameters, drive the four inputs from a table of ``in-S1.csv`` with
zero-order hold, simulate 0 to 172 800 s with a 900 s output interval, and
export the eight outputs to CSV. The host machine needs the Python runtime of
:ref:`fmu-runtime-contract`.

**MATLAB pyenv.** Point ``pyenv`` at an environment where ``tmhp`` is
installed with the ``integrations`` extra (the slave class below imports
PythonFMU), with ``ExecutionMode="OutOfProcess"``, which keeps Python's
libraries out of MATLAB's process. ``import tmhp`` does not load h5py, but
the irradiance functions of ``tmhp.weather`` do (through pvlib) when a
calculation needs pvlib, and h5py's HDF5 library clashes with the one MATLAB
holds in its own process. Then step
``py.tmhp.integrations.fmu.TmhpAshpbSlave`` over ``in-S1.csv`` as
``tests/compat/scenarios.py`` does, and write the outputs with
``writetable``. This path calls TMHP in a Python process that MATLAB
starts, not through the FMU.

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
