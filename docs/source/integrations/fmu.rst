==========
FMU export
==========

TMHP's FMU wraps :class:`~tmhp.AirSourceHeatPumpBoiler` (ASHPB) as an FMI
Co-Simulation component. The FMI master owns the communication schedule;
the FMU owns the ASHPB's tank state and advances it through
:meth:`~tmhp.AirSourceHeatPumpBoiler.step` at each ``do_step`` call.

Use this path when TMHP needs to participate in a tool-level
co-simulation workflow, or when a non-Python master should drive a
cycle-resolved ASHPB with explicit FMI variables. Only the ASHPB is
exported as an FMU; run the other models in Python.

Install the optional FMU tooling
================================

The core TMHP package does not install PythonFMU or FMPy. Add the
``integrations`` extra when building or smoke-testing the FMU:

.. code-block:: bash

   uv sync --locked --no-dev --extra integrations

This installs:

- ``pythonfmu`` for building the FMI 2.0 co-simulation FMU.
- ``pythonfmu3`` (1.x) for building the FMI 3.0 co-simulation FMU.
- ``fmpy`` for model-description validation and local smoke simulation.

Build and simulate
==================

Run both commands from the repository root after installing the extra.
The ``-d .`` option selects the current directory for output. A bare
trailing dot would pass the entire directory as input files.

Build the FMI 2.0 archive first.

.. code-block:: bash

   uv run --no-sync pythonfmu build -f src/tmhp/integrations/fmu.py -d .

PythonFMU writes ``TmhpAshpbSlave.fmu`` into the current output
directory.

Then build the FMI 3.0 archive.

.. code-block:: bash

   uv run --no-sync pythonfmu3 build -f src/tmhp/integrations/fmu3.py -d .

PythonFMU3 writes ``TmhpAshpbFmi3Slave.fmu``. Its archive carries export
libraries for Linux and Windows (x86-64) and macOS (x86-64 and arm64); the
FMI 2.0 archive carries Linux and Windows only. On Linux and macOS the
library named after the model loads ``libpythonfmu-backend`` from the same
folder, so keep the two together when unpacking or repackaging. When the
importer has no Python loaded, it opens ``libpython`` itself and tries, in
order, the ``PYTHONFMU_PYTHON_LIBRARY`` environment variable (a full path),
``resources/pythonfmu_libpython.txt`` (the shared ``libpython`` of the Python
that built the FMU, written when that Python has one), and common library
names.

Validate both archives, then run a one-hour simulation for each archive
that FMPy can load on this host. On macOS only the FMI 3.0 archive
runs. Save the following as ``check_fmu.py`` beside the archives and run
``uv run --no-sync python check_fmu.py``.

.. code-block:: python

   from fmpy import simulate_fmu, supported_platforms
   from fmpy.util import can_simulate
   from fmpy.validation import validate_fmu

   outputs = ["E_cmp", "E_tot", "Q_ref_tank", "cop_sys", "T_tank_w", "hp_is_on", "converged"]
   results = {}
   for archive in ("TmhpAshpbSlave.fmu", "TmhpAshpbFmi3Slave.fmu"):
       problems = validate_fmu(archive)
       if problems:
           raise ValueError(problems)
       runnable, _ = can_simulate(supported_platforms(archive))
       if not runnable:
           print(archive, "validated, no compatible binary on this host")
           continue
       result = simulate_fmu(
           archive,
           start_values={"dhw_draw": 5e-5},
           stop_time=3600.0,
           output_interval=300.0,
           output=outputs,
       )
       results[archive] = result
       print(archive, result["time"][-1], result["T_tank_w"][-1])

The draw of 3 L/min gives the heat pump a load. The last row should
reach 3,600 s. FMPy's ``simulate_fmu`` records numeric and Boolean
outputs here. Both FMUs also expose the String output ``failure_reason``.
Read it through an importer that supports String variables.

FMI and FMU in one minute
=========================

FMI, the Functional Mock-up Interface, is a Modelica Association standard
for exchanging dynamic models between simulation tools. An FMU,
Functional Mock-up Unit, is the packaged model artifact: a ZIP archive
with XML metadata and implementation files exposed through the FMI API
(`FMI specification <https://fmi-standard.org/docs/main/>`_).

FMI separates several interface types. TMHP targets Co-Simulation, where
the importing tool owns the communication schedule, sets inputs at
communication points, calls ``do_step``, and reads outputs. In
Co-Simulation, the FMU abstracts its internal computation from the
importer; the importer coordinates time advancement and data exchange
across connected components (`FMI for Co-Simulation
<https://fmi-standard.org/docs/main/#fmi-for-co-simulation>`_).

FMI 3.0 is a separate major standard, not a container that automatically
includes FMI 2.0. The FMI 3.0.2 specification states compatibility in
terms of the same major version and any minor version, and adds FMI 3.0
features such as Scheduled Execution, clocks, early return, event mode,
intermediate update, array variables, and additional scalar types
(`FMI 3.0.2 specification
<https://fmi-standard.org/docs/3.0.2/>`_). For tool reach, TMHP therefore
ships two adapters over the same ASHPB ``step()``:

- :mod:`tmhp.integrations.fmu` builds an FMI 2.0 Co-Simulation FMU with
  ``pythonfmu``. This is the conservative compatibility path.
- :mod:`tmhp.integrations.fmu3` builds an FMI 3.0 Co-Simulation FMU with
  ``pythonfmu3``. This is the modern-major-version path. It does not
  expose clocks, Scheduled Execution, or arrays because the TMHP FMU is a
  scalar one-step heat-pump component.

The FMI 2.0 and 3.0 adapters call the same ASHPB ``step()`` kernel and
expose the same scalar parameters, inputs, and outputs.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="fmi-compare"></div>

The practical benefit is tool reach. The FMI project maintains a tools
catalog across importers, exporters, platforms, and FMI versions (`FMI
tools <https://fmi-standard.org/tools/>`_). A 2025 FMI project note
reported 250 listed tools, including 178 Co-Simulation importers and 133
Co-Simulation exporters (`FMI tools milestone
<https://fmi-standard.org/news/2025-07-14-fmi-supported-by-250-tools/>`_).

What becomes possible
=====================

The FMU turns the ASHPB from a Python-only model into a reusable
co-simulation component. That enables:

- putting the same cycle-resolved heat pump behind a Modelica plant loop, an
  EnergyPlus envelope FMU, a Python regression harness, or a controller
  model;
- comparing native Python ``analyze_dynamic()`` results against the FMU's
  results under the same weather and draw schedules;
- running parameter sweeps or controller experiments without rewriting
  the TMHP cycle model for every host tool;
- keeping thermal physics, plant control, building loads, and
  post-processing in the tools that already model each part best.

Select a block to follow one interval from the weather and hot-water
draw inputs through the boiler FMU. The host reads power and tank
temperature from the outputs. The FMU keeps the updated state for the
next interval.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="fmu-example"></div>

How one communication step works
================================

Select any of the six messages to trace one communication step. The
master sets the inputs, calls ``do_step``, and reads the outputs. The
adapter advances the ASHPB state with one ``step()`` call.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="fmu-seq"></div>

The headline difference between the two adapters lives in that ``do_step``
return: the FMI 2.0 slave returns a bare ``bool``, while the FMI 3.0 slave
returns an ``Fmi3StepResult``, which can also carry ``fmi3Error`` (see
:ref:`fmu-invalid-inputs`). Either way, ``step()`` is the only TMHP call per
communication step, which is what keeps the FMU output aligned with a native
``analyze_dynamic()`` run.

.. _fmu-runtime-contract:

Runtime contract
================

The FMU is a tool-coupling artifact, not a hermetic binary. Install Python,
TMHP and its dependencies (CoolProp, NumPy, SciPy and the others) on every
machine that runs the FMU, built for its operating system, architecture and
Python version.

- **Python in the host process.** FMPy loads the FMU into its own Python
  process and needs nothing more. A host that does not load Python itself
  (fmusim, OMSimulator, Simulink) needs ``PYTHONPATH`` to name TMHP and its
  packages for both FMUs. On Linux the FMI 2.0 FMU also needs ``libpython``
  preloaded with ``LD_PRELOAD``; the FMI 3.0 FMU opens it itself, and a
  preload decides which Python it runs. On Windows the host must find
  ``python3.dll`` (:ref:`compat-fmusim`). Simulink on Linux also needs
  ``PYTHONHOME`` set to the interpreter's prefix (:ref:`compat-simulink`).
- **One BLAS thread.** Run as an FMU in a process that has not loaded NumPy,
  the adapters set ``OPENBLAS_NUM_THREADS=1`` unless the environment already
  sets it. The setting then holds for the whole host process and the
  programs it starts afterwards: OpenBLAS loaded later in that process uses
  one thread. Set the variable before starting the host to choose another
  value.
- **Crash at exit.** OMSimulator 2.1.3 can die with ``SIGSEGV`` or
  ``SIGABRT`` when its process exits, after a complete run whose result file
  is already written: 1 of 1500 runs with the adapters' defaults, 0 of 1500
  with ``OPENBLAS_NUM_THREADS=1`` set in the environment
  (:ref:`compat-omsimulator`). A Linux process that runs the FMU in FMPy can
  end the same way, in 3 of about 200 CI jobs of four runs each
  (:ref:`compat-fmpy`). Judge such a run by its result file, not by the exit
  status alone.

Both adapters intentionally target Co-Simulation only:

- TMHP exposes no continuous state derivatives for FMI model exchange.
- The ASHPB state is advanced in one pass for each communication step.
- Save-state and rollback support are outside the current adapter scope.
- A non-finite real output (NaN or infinity) is reported as 0, so the
  importer never receives one. On a step on which the compressor did not
  run, ``cop_sys`` is therefore 0, not NaN: a host that averages COP over
  the steps must leave out those with ``hp_is_on`` false, or the mean is
  biased low.

The FMI 3.0 adapter returns ``Fmi3StepResult``; how both adapters answer a
step they cannot take is described in :ref:`fmu-invalid-inputs`. It otherwise
exposes the
same scalar inputs and outputs as the FMI 2.0 adapter so regression tests can
compare both FMUs against the same native ``analyze_dynamic()`` schedule.

Compatible host examples
========================

An FMU is useful only if the importing environment can load both the FMI
interface and the runtime dependencies of the packaged model. TMHP's
current PythonFMU-based FMU is therefore best treated as a transparent
co-simulation package that still needs a compatible Python environment.
Within that constraint, the same FMU can be used in several
well-established ecosystems:

.. list-table::
   :header-rows: 1
   :widths: 22 30 32 16

   * - Host ecosystem
     - Official capability
     - Example TMHP use
     - Verified
   * - `Modelica Buildings Library
       <https://simulationresearch.lbl.gov/modelica/>`_
     - LBNL's Buildings library provides open-source dynamic models for
       buildings, district energy systems, storage, HVAC, and controls,
       and documents use cases such as rapid prototyping, integrated
       energy-system testing, controls development, and Spawn/EnergyPlus
       coupling.
     - Place a TMHP ASHPB FMU inside a Modelica hydronic plant, compare
       it with Modelica-native heat-pump models, or study refrigerant
       choices in a district-energy controls scenario.
     - Weather coupling (L4)
   * - `Spawn of EnergyPlus
       <https://www.energy.gov/cmei/buildings/articles/spawn-energyplus-spawn>`_
       and `EnergyPlusToFMU
       <https://simulationresearch.lbl.gov/fmu/EnergyPlus/export/>`_
     - Spawn is described by DOE as a BEM-controls engine based on FMI
       and Modelica; EnergyPlusToFMU exports EnergyPlus 8.0+ models as
       co-simulation FMUs that can be linked to system models such as
       Modelica/Dymola HVAC models.
     - Use EnergyPlus for loads and envelope, TMHP for heat-pump
       thermodynamics, and a separate controller or plant model for
       supervisory logic.
     - Not tested
   * - `OpenModelica / OMSimulator
       <https://openmodelica.org/doc/OpenModelicaUsersGuide/v1.26.3/omsimulator.html>`_
       and `Dymola
       <https://www.3ds.com/products/catia/dymola/export-capabilities-interfacing-other-software>`_
     - Modelica toolchains can import FMUs and build composite
       co-simulation models that combine Modelica and non-Modelica
       submodels.
     - Couple TMHP with equation-based tanks, hydronic loops, storage,
       district plants, or control sequences without translating TMHP to
       Modelica.
     - OMSimulator, FMI 2.0
   * - `FMPy <https://github.com/CATIA-Systems/FMPy>`_
     - FMPy is a Python library, GUI, CLI, and notebook-oriented tool for
       inspecting and simulating FMUs across FMI 1.0, 2.0, and 3.0.
     - Validate the exported FMU, run local smoke simulations, and keep
       regression tests aligned with native TMHP Python simulations.
     - FMI 2.0 and 3.0, L0–L3 (Linux, Windows)
   * - `Simulink FMU block
       <https://www.mathworks.com/help/simulink/ref_extras/fmu.html>`_
     - Simulink can import FMUs; its Co-Simulation mode integrates FMUs
       that may contain local solvers for tool coupling.
     - Drive TMHP from controller prototypes, supervisory logic, or
       hardware-in-the-loop style experiments while preserving the same
       heat-pump FMU interface.
     - FMI 2.0; FMI 3.0 up to L2

The *Verified* column summarizes :doc:`compatibility`, which also covers
fmusim, the Modelica Association's reference importer (verified on Linux and
Windows for both FMI versions).

EnergyPlus itself cannot import these FMUs.
``ExternalInterface:FunctionalMockupUnitImport`` accepts FMI 1.0 FMUs only,
and TMHP ships FMI 2.0 and 3.0. Inside EnergyPlus, use
:doc:`energyplus-python`. EnergyPlus can still take part in an FMI
co-simulation when it is exported as an FMU (EnergyPlusToFMU) or coupled
through Spawn.

Inputs and outputs
==================

At initialization, the master can set seven parameters that stay fixed
for the run. At each communication step it can update four inputs and
read eight outputs.

Both FMUs declare units in ``modelDescription.xml`` and list all eight
outputs as initial unknowns. Under ``ModelStructure``, FMI 2.0 groups
``Unknown`` elements inside ``InitialUnknowns``. FMI 3.0 lists each
``InitialUnknown`` directly under ``ModelStructure``.

When ``preset`` is empty, the FMU uses the model’s equipment defaults
and ignores ``V_cmp_disp_cc`` and ``dV_fan_a_rated``. To use
``validated_rule_set``, set both values to finite, positive numbers.

.. _fmu-fixed-settings:

What the FMU does not expose
----------------------------

The FMU builds the model as
``AirSourceHeatPumpBoiler(ref=ref, hp_capacity=hp_capacity)``, plus the
preset's arguments when ``preset`` is set. Every other constructor argument
keeps its default. Among them:

- the tank: 151 L (radius ``r0`` 0.2 m, height ``H`` 1.2 m);
- the set points: the heat pump charges the tank from 60 °C to 65 °C;
- the hot water drawn through ``dhw_draw``: a mixing valve blends tank and
  mains water to 40 °C. It passes the mains water alone while the mains is
  at least that warm, and otherwise the tank water alone while the tank is
  cooler than that.

The FMU's default refrigerant is ``R290``, the model's own. Its condensing
limit, 75 °C, lies above the upper set point plus the tank heat exchanger's
approach at the nominal capacity, so the set points above hold with or
without the ``validated_rule_set`` preset and building the model issues no
warning. A refrigerant whose compressor envelope ends lower caps the upper
set point at the bubble point at its condensing limit's pressure less that
approach, and building the model issues a warning. For a pure refrigerant
that bubble point is the condensing limit itself; for a blend it lies lower
by the glide. The R32 condensing limit is 65 °C: with
``ref = "R32"`` the tank is charged from 53.0 °C to 58.0 °C without a
preset, with a 7.0 K approach, and from 55.0 °C to 60.0 °C with the
``validated_rule_set`` preset, whose tank heat exchanger works against the
tank temperature without circulating water and has a 5.0 K approach. To
change any of these settings, edit the constructor call in the adapter file
before building, or run the model in Python.

.. list-table::
   :header-rows: 1
   :widths: 22 26 52

   * - Causality
     - Variable
     - Meaning
   * - Parameter
     - ``ref``
     - Refrigerant name. Default ``R290``.
   * - Parameter
     - ``hp_capacity``
     - Nominal heat-pump capacity. Default 15,000 W.
   * - Parameter
     - ``T_tank_w_init``
     - Initial tank-water temperature. Default 55 °C.
   * - Parameter
     - ``T_sur``
     - Surrounding temperature for tank losses. Default 20 °C.
   * - Parameter
     - ``preset``
     - Equipment preset name. Default empty string.
   * - Parameter
     - ``V_cmp_disp_cc``
     - Compressor displacement for the selected preset. Default 0 cm³.
   * - Parameter
     - ``dV_fan_a_rated``
     - Rated outdoor fan airflow for the selected preset. Default
       0 m³/s.
   * - Input
     - ``T0``
     - Outdoor air temperature in degrees Celsius.
   * - Input
     - ``RH_out``
     - Outdoor relative humidity for the frost correction, as a fraction
       from 0 to 1; a value above 1 up to 1.1 (the EPW limit of 110%) is used
       as 1. The start value ``-1`` uses the model default (84% for the
       standard frost correction). Leave the input at its start value when
       no weather humidity is available.
   * - Input
     - ``dhw_draw``
     - Service-water draw-off in ``m3/s``.
   * - Input
     - ``T_sup_w``
     - Mains make-up water temperature in degrees Celsius.
   * - Output
     - ``E_cmp``
     - Compressor electric power in watts, averaged over the
       communication step.
   * - Output
     - ``E_tot``
     - Total system electric power in watts, averaged over the
       communication step.
   * - Output
     - ``Q_ref_tank``
     - Refrigerant-to-tank heat transfer in watts, averaged over the
       communication step.
   * - Output
     - ``cop_sys``
     - System COP including auxiliary loads, of the cycle while it ran
       (equal to ``Q_ref_tank / E_tot``). 0 on a step on which the
       compressor did not run (``hp_is_on`` false).
   * - Output
     - ``T_tank_w``
     - Tank-water temperature at the end of the step in degrees Celsius.
   * - Output
     - ``hp_is_on``
     - Whether the compressor ran at any time during the step.
   * - Output
     - ``converged``
     - Whether the TMHP cycle solve accepted the step result.
   * - Output
     - ``failure_reason``
     - Step-level diagnostic reason, or ``none``.

.. _fmu-invalid-inputs:

Invalid importer inputs
=======================

Before advancing the internal state, the slave checks the step it is asked
to take. A step it refuses changes nothing the importer can observe: the
carried model state, the step counter, the time and every output keep the
values of the last accepted step. The reason (which value, and what it was)
goes to the importer's log callback with the returned status (discard or
error). The PythonFMU and PythonFMU3 bridges forward it only while debug
logging is on: ``loggingOn`` at instantiation, or a later
``fmi2SetDebugLogging`` / ``fmi3SetDebugLogging`` call (FMPy:
``simulate_fmu(..., debug_logging=True)``).

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * - Refused step
     - FMI 3.0 status
     - FMI 2.0 status
   * - Unusable input or parameter value: non-finite ``T0``, ``T_sup_w`` or
       ``T_sur``, negative or non-finite ``dhw_draw``, or ``RH_out`` outside
       0 to 1.1 that is not the start value ``-1``
     - ``fmi3Discard``
     - ``fmi2Discard``
   * - Illegal ``doStep`` argument: a non-finite communication point, or a
       communication step size that is not finite and positive
     - ``fmi3Error``
     - ``fmi2Discard``

Under FMI 3.0, ``fmi3Discard`` keeps "the same state as before the call"
(FMI 3.0.2, section 2.2.4). An importer may correct an input and repeat the
step from the same communication point, and the result is the one an
uninterrupted run with the corrected input gives. ``T_sur`` is a fixed
parameter and cannot be corrected that way. An importer that does not try
another approach must end the run, as the standard requires. ``fmi3Error``
answers illegal arguments (section 2.2.4) and ends the run: the instance is
then terminated (section 2.3.1) and answers any further step with
``fmi3Error`` until it is reset. The adapter never uses ``earlyReturn`` to
signal a refused step (section 4.2.1).

Under FMI 2.0 a discarded step ends the run: PythonFMU reports
``fmi2Terminated`` with ``fmi2LastSuccessfulTime`` at the communication point
of the refused step, and it offers no FMU-state restore to repeat the step
from. FMPy's ``simulate_fmu`` then returns the result up to that point
without raising; the log line gives the reason. PythonFMU has no
``fmi2Error`` path (it maps ``False`` to ``fmi2Discard`` and a Python
exception to ``fmi2Fatal``), so an illegal step size is discarded as well.

PythonFMU3 (1.x) sets the ``earlyReturn``, ``eventHandlingNeeded`` and
``terminateSimulation`` arguments of ``fmi3DoStep`` to false for every step,
refused or not. After a refused step it sets
``lastSuccessfulTime`` to the communication point the step started from; FMI
leaves that value undefined after a discard or an error, so an importer
should rely on the returned status instead.
FMPy's ``simulate_fmu`` raises ``FMICallException`` for an FMI 3.0 discard or
error.

Relationship to native Python simulation
========================================

The FMU path is intentionally aligned with native dynamic simulation:
each ``do_step`` call maps to one public
:meth:`~tmhp.AirSourceHeatPumpBoiler.step` call. Inside that call the
tank thermostat is followed to its switching events, so a 10–15 min
communication interval does not run the compressor past the tank's upper
set point; the heat and power outputs are the averages over the
interval, and multiplying them by the step size gives energy (see
:ref:`time-step-and-thermostat`). For smoke testing,
compare FMU outputs against a native ``analyze_dynamic()`` run over the
same schedule, especially ``E_cmp``, ``E_tot``, ``Q_ref_tank``,
``cop_sys``, and ``T_tank_w``.

API reference
=============

See :mod:`tmhp.integrations.fmu` and :mod:`tmhp.integrations.fmu3`.
