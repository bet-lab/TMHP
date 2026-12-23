================================
Run the host compatibility tests
================================

Run a host of :doc:`/integrations/compatibility` on your own machine: the
command line that writes a scenario's inputs, the same-commit reference and
the receipt, the job each CI host runs, and the procedure for the hosts the
CI cannot run. :doc:`host-protocol` defines the scenarios, the tolerances and
the receipt format, and gives the sources.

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

.. _compat-fmpy:

Running FMPy
------------

The FMPy job is ``tests/compat/hosts/fmpy/run.py``. For each scenario the
driver starts a Python process of its own; FMPy loads the FMU into that
process, so the embedded interpreter needs no preload. L0 is
``fmpy.validation.validate_fmu``. The scenario then runs through
``fmpy.simulate_fmu`` in co-simulation, with the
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

On Linux the process can die at its exit after a complete run, as under
OMSimulator (see :ref:`compat-omsimulator`): 3 of about 200 CI jobs ended
with ``corrupted double-linked list`` after every level had passed. The
process therefore writes its receipt, prints its verdict as its last line and
only then exits. The driver keeps that verdict when the process ends with the
exit code it announced, or with SIGSEGV or SIGABRT after that line; the
receipt then carries a note naming the crash. Another signal, a crash before
the last line, any other exit code, or no exit within 20 minutes fails the
run, and a passed L1 in a receipt already written becomes a failed one.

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
In that teardown scipy's ``_uarray`` extension frees its exception type
while a dictionary still refers to it, and the write into the freed block
caused a SIGSEGV in 16 of 360 runs of S2-3600;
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
a nonzero driver exit. CI recognizes only this exact FMI 3.0 refusal
(:ref:`compat-ci-runs`).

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

On the refused step Simulink R2026b Update 4 shows the FMU's message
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

.. _ci-runs-and-the-status-column:
.. _compat-ci-runs:

CI runs and the matrix
======================

The EnergyPlus plugin row of the compatibility matrix runs in
``energyplus.yml``, one job per EnergyPlus release, each leaving a receipt.
The FMPy, fmusim, OMSimulator, Buildings and Simulink rows run in the
``Host compatibility`` workflow (``compat.yml``): on pull requests and
``main`` pushes that touch ``src/tmhp/integrations/``, ``tests/compat/``, the
FMU build helper, the workflow, ``pyproject.toml`` or ``uv.lock``, and once
a month so a new host image or package release shows up. That workflow is
informational, not a required check: a red job is a finding about a host, and
its receipts say which level failed or was blocked. CI keeps the raw receipts
and logs.

Two results are expected limitations. The drivers still return failure for
them, but their jobs pass, with the limitation in the job summary, as long as
they show exactly this on Linux x86-64:

* OMSimulator 2.1.3 (``2.1.3~9-ge3a3aeb4-linux-notlm-debug``) refuses
  the FMI 3.0 archive in all four scenarios, blocking L0 through L3.
* Simulink R2026b Update 4 (``26.2.0.3491903``) passes L0 through L2 in
  S3 with FMI 3.0. It logs the refusal at 10,800 s and preserves the refused
  step's outputs but continues to 21,600 s, failing L3.

A missing receipt, a different failure, a changed build in those jobs or a
recovery fails the check, so that a maintainer reviews the evidence and retires
an obsolete expectation. So that an expected limitation never hides a new
failure, each FMI version of Simulink and the FMI 2.0 OMSimulator runs put S3
in a job of its own, apart from S1 and both S2 runs. The OMSimulator FMI 3.0
job keeps all four scenarios together, as every one of them is blocked.

The levels, versions and dates of the matrix are edited by hand in a pull
request, from the receipts. A pull request that changes a row checks it against
its own run and updates the date and the link.

.. _manual-hosts:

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

