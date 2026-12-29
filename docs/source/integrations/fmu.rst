.. index:: ! FMU, ! FMI

==========
FMU export
==========

TMHP's FMU wraps :class:`~tmhp.AirSourceHeatPumpBoiler` (ASHPB) as an FMI
Co-Simulation component, so that a plant, a controller or a building model in
another tool can drive it (:ref:`fmu-hosts`). The FMI master owns the
communication schedule; the FMU owns the ASHPB's tank state and advances it
through :meth:`~tmhp.AirSourceHeatPumpBoiler.step` at each ``do_step`` call.
Only the ASHPB is exported as an FMU; run the other models in Python.
:ref:`integration-vocabulary` explains FMI, FMU and master.

EnergyPlus itself cannot import these FMUs.
``ExternalInterface:FunctionalMockupUnitImport`` accepts FMI 1.0 FMUs only,
and TMHP ships FMI 2.0 and 3.0. Inside EnergyPlus, use
:doc:`energyplus-python`.

.. _what-becomes-possible:

Select a block to follow one interval through the FMU.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="fmu-example"></div>

.. _install-the-optional-fmu-tooling:

Build and simulate
==================

Run the commands from the repository root. The core package does not install
the FMU tools; the ``integrations`` extra adds PythonFMU and PythonFMU3, which
build the archives, and FMPy, which validates and runs them.

.. code-block:: bash

   uv sync --locked --no-dev --extra integrations

There is one archive for each FMI version (:ref:`fmu-two-versions`). This
command writes the FMI 2.0 archive, ``TmhpAshpbSlave.fmu``:

.. code-block:: bash

   uv run --no-sync pythonfmu build -f src/tmhp/integrations/fmu.py -d .

This one writes the FMI 3.0 archive, ``TmhpAshpbFmi3Slave.fmu``:

.. code-block:: bash

   uv run --no-sync pythonfmu3 build -f src/tmhp/integrations/fmu3.py -d .

Without a clone, install the extra with pip
(:doc:`/getting-started/installation`), print the folder of the two adapters
and give the file in it to ``-f``:

.. code-block:: bash

   python -c "import tmhp.integrations as adapters; print(adapters.__path__[0])"
   pythonfmu build -f <folder>/fmu.py -d .
   pythonfmu3 build -f <folder>/fmu3.py -d .

The ``-d .`` option selects the current directory for output. A bare trailing
dot would pass the entire directory as input files.

To check the archives, save the following as ``check_fmu.py`` beside them and
run ``uv run --no-sync python check_fmu.py``. It validates both and simulates
one hour, with a hot-water draw of 3 L/min, for each archive that FMPy can load
on this machine. On macOS only the FMI 3.0 archive runs.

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

Each archive that runs ends at 3,600 s with the tank at 63.5 °C.

.. _fmu-two-versions:

FMI 2.0 or FMI 3.0
==================

Both archives call the same ``step()`` and have the same parameters, inputs and
outputs. Build the version your program imports; `FMI tools
<https://fmi-standard.org/tools/>`_ lists the versions each program supports.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="fmi-compare"></div>

If it imports both, the FMI 3.0 archive runs on one more platform and lets the
importer recover from a refused step:

.. list-table::
   :header-rows: 1
   :widths: 28 34 38
   :class: stack-narrow stack-term

   * - Difference
     - FMI 2.0
     - FMI 3.0
   * - Adapter
     - :mod:`tmhp.integrations.fmu`
     - :mod:`tmhp.integrations.fmu3`
   * - Binaries
     - Linux and Windows (x86-64)
     - Linux and Windows (x86-64), macOS (x86-64 and arm64)
   * - After a refused step (:ref:`fmu-invalid-inputs`)
     - The run ends.
     - The importer can correct the input and repeat the step.
   * - Outputs as initial unknowns in ``modelDescription.xml``
     - ``Unknown`` elements inside ``InitialUnknowns``
     - ``InitialUnknown`` elements directly under ``ModelStructure``

Both are for Co-Simulation only. They give no state derivatives for Model
Exchange, and an importer cannot save the FMU's state and roll back to it. The
FMI 3.0 archive uses scalars only: no clocks, Scheduled Execution or arrays.

.. _fmu-runtime-contract:

Runtime contract
================

The FMU is a tool-coupling artifact, not a hermetic binary. Install Python,
TMHP and its dependencies (CoolProp, NumPy, SciPy and the others) on every
machine that runs the FMU, built for its operating system, architecture and
Python version. The importing program then has to find them:

.. list-table::
   :header-rows: 1
   :widths: 30 70
   :class: stack-narrow stack-term

   * - Importing program
     - What it needs
   * - FMPy
     - Nothing more. It loads the FMU into its own Python process.
   * - A program that does not load Python itself (fmusim, OMSimulator,
       Simulink)
     - ``PYTHONPATH`` naming TMHP and its packages, for both FMUs.
   * - The same, on Linux
     - For the FMI 2.0 FMU, ``libpython`` preloaded with ``LD_PRELOAD``. The
       FMI 3.0 FMU opens it itself, and a preload decides which Python it runs.
       Simulink on Linux also needs ``PYTHONHOME`` set to the interpreter's
       prefix (:ref:`compat-simulink`).
   * - The same, on Windows
     - ``python3.dll`` where the program finds it (:ref:`compat-fmusim`).

When you unpack or repackage an archive on Linux or macOS, keep the library
named after the model and ``libpythonfmu-backend`` in the same folder: the first
loads the second.

The FMU also changes the process it runs in. In a process that has not loaded
NumPy, the adapters set ``OPENBLAS_NUM_THREADS=1`` unless the environment
already sets it. The setting then holds for the whole host process and the
programs it starts afterwards: OpenBLAS loaded later in that process uses one
thread. Set the variable before starting the host to choose another value.

.. dropdown:: Where the FMI 3.0 FMU looks for Python

    When the importer has no Python loaded, the FMI 3.0 FMU opens ``libpython``
    itself. It tries, in order:

    1. the ``PYTHONFMU_PYTHON_LIBRARY`` environment variable (a full path);
    2. ``resources/pythonfmu_libpython.txt`` in the archive: the shared
       ``libpython`` of the Python that built the FMU, written when that Python
       has one;
    3. common library names.

.. dropdown:: A host on Linux can crash at exit, after a complete run

    A process that ran the FMU can die with ``SIGSEGV`` or ``SIGABRT`` when it
    exits, after its result file is already written. In OMSimulator 2.1.3 it was
    1 of 1500 runs with the adapters' defaults, 0 of 1500 with
    ``OPENBLAS_NUM_THREADS=1`` set in the environment
    (:ref:`compat-omsimulator`); in FMPy, 3 of about 200 CI jobs of four runs
    each (:ref:`compat-fmpy`). Judge such a run by its result file, not by the
    exit status alone.

How one communication step works
================================

Select any of the six messages to trace one communication step. The master
sets the inputs, calls ``do_step``, and reads the outputs. The adapter
advances the ASHPB state with one ``step()`` call.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="fmu-seq"></div>

.. _relationship-to-native-python-simulation:

Because that call is the only one, the FMU gives the results of a native
:meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_dynamic` run over the same
schedule. To check an installation, compare ``E_cmp``, ``E_tot``,
``Q_ref_tank``, ``cop_sys`` and ``T_tank_w`` of the two. Inside the call the
tank thermostat is followed to its switching events, so a communication step
of 10 to 15 min does not run the compressor past the tank's upper set point
(:ref:`time-step-and-thermostat`).

Inputs and outputs
==================

At initialization, the master can set seven parameters that stay fixed for the
run. At each communication step it can update four inputs and read eight
outputs. ``modelDescription.xml`` declares the units.

.. list-table:: Parameters
   :name: fmu-parameters
   :header-rows: 1
   :widths: 24 20 56
   :class: stack-narrow stack-entry

   * - Parameter
     - Default
     - Meaning
   * - ``ref``
     - ``R290``
     - Refrigerant name.
   * - ``hp_capacity``
     - 15,000 W
     - Nominal heat-pump capacity.
   * - ``T_tank_w_init``
     - 55 °C
     - Tank-water temperature at the start.
   * - ``T_sur``
     - 20 °C
     - Surrounding temperature for tank losses.
   * - ``preset``
     - empty
     - Equipment preset name.
   * - ``V_cmp_disp_cc``
     - 0 cm³
     - Compressor displacement for the preset.
   * - ``dV_fan_a_rated``
     - 0 m³/s
     - Rated outdoor fan airflow for the preset.

When ``preset`` is empty, the FMU uses the model's equipment defaults and
ignores ``V_cmp_disp_cc`` and ``dV_fan_a_rated``. To use
``validated_rule_set``, set both values to finite, positive numbers.

.. list-table:: Inputs
   :name: fmu-inputs
   :header-rows: 1
   :widths: 18 20 62
   :class: stack-narrow stack-entry

   * - Input
     - Start value
     - Meaning
   * - ``T0``
     - 7 °C
     - Outdoor air temperature.
   * - ``RH_out``
     - ``-1``
     - Outdoor relative humidity for the frost correction, as a fraction from 0
       to 1; a value above 1 up to 1.1 (the EPW limit of 110%) is used as 1. The
       start value uses the model default (84% for the standard frost
       correction). Leave it there when no weather humidity is available.
   * - ``dhw_draw``
     - 0 m³/s
     - Hot-water draw at the tap, after the mixing valve.
   * - ``T_sup_w``
     - 15 °C
     - Mains make-up water temperature.

.. list-table:: Outputs
   :name: fmu-outputs
   :header-rows: 1
   :widths: 22 18 60
   :class: stack-narrow stack-entry

   * - Output
     - Unit or type
     - Meaning
   * - ``E_cmp``
     - W
     - Compressor electric power, averaged over the communication step.
   * - ``E_tot``
     - W
     - Total system electric power, averaged over the communication step.
   * - ``Q_ref_tank``
     - W
     - Refrigerant-to-tank heat transfer, averaged over the communication step.
   * - ``cop_sys``
     - 1
     - System COP including auxiliary loads, of the cycle while it ran (equal to
       ``Q_ref_tank / E_tot``). 0 on a step on which the compressor did not run
       (``hp_is_on`` false).
   * - ``T_tank_w``
     - °C
     - Tank-water temperature at the end of the step.
   * - ``hp_is_on``
     - Boolean
     - Whether the compressor ran at any time during the step.
   * - ``converged``
     - Boolean
     - Whether the TMHP cycle solve accepted the step result.
   * - ``failure_reason``
     - String
     - Step-level diagnostic reason, or ``none``
       (:doc:`/results/failure-reasons`). Read it through an importer that
       supports String variables; FMPy's ``simulate_fmu`` records none.

Heat and power are averages, so multiplying them by the step size gives energy.
In the third step of the run above, the tank reaches its upper set point and the
heat pump stops: ``Q_ref_tank`` is 2,473 W, although the heat pump delivers
15,000 W while it runs.

A non-finite real output (NaN or infinity) is reported as 0, so the importer
never receives one. On a step on which the compressor did not run, ``cop_sys``
is therefore 0, not NaN: a host that averages COP over the steps must leave out
those with ``hp_is_on`` false, or the mean is biased low.

.. _fmu-fixed-settings:

What the FMU does not expose
----------------------------

The FMU builds the model as
``AirSourceHeatPumpBoiler(ref=ref, hp_capacity=hp_capacity)``, plus the
preset's arguments when ``preset`` is set. Every other constructor argument
keeps its default. Among them:

- the tank: 151 L (radius ``r0`` 0.2 m, height ``H`` 1.2 m);
- the set points: the heat pump charges the tank from 60 °C to 65 °C, or lower
  with a refrigerant whose compressor envelope ends lower;
- the hot water drawn through ``dhw_draw``: a mixing valve blends tank and
  mains water to 40 °C. It passes the mains water alone while the mains is
  at least that warm, and otherwise the tank water alone while the tank is
  cooler than that.

To change any of these settings, edit the constructor call in the adapter file
before building, or run the model in Python.

.. dropdown:: The set points with another refrigerant

    The FMU's default refrigerant is ``R290``, the model's own. Its condensing
    limit, 75 °C, lies above the upper set point plus the tank heat exchanger's
    approach at the nominal capacity, so the set points above hold with or
    without the ``validated_rule_set`` preset and building the model issues no
    warning.

    A refrigerant whose compressor envelope ends lower caps the upper set point
    at the bubble point at its condensing limit's pressure less the approach at the
    smallest duty the compressor runs at, and building the model issues a warning. For a
    pure refrigerant that bubble point is the condensing limit itself; for a blend it
    lies lower by the glide. The R32 condensing limit is 65 °C: with ``ref = "R32"`` the
    tank is charged from 60.0 °C to 63.2 °C without a preset, with a 1.8 K approach at
    that duty, and from 60.0 °C to 63.9 °C with the ``validated_rule_set`` preset, whose
    tank heat exchanger works against the tank temperature without circulating water
    and has a 1.1 K approach.

.. _fmu-invalid-inputs:

Invalid importer inputs
=======================

Before advancing the internal state, the slave checks the step it is asked
to take. A step it refuses changes nothing the importer can observe: the
carried model state, the step counter, the time and every output keep the
values of the last accepted step.

.. list-table::
   :header-rows: 1
   :widths: 52 24 24
   :class: stack-narrow stack-term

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

The reason (which value, and what it was) goes to the importer's log callback
with the returned status. The PythonFMU and PythonFMU3 bridges forward it only
while debug logging is on: ``loggingOn`` at instantiation, or a later
``fmi2SetDebugLogging`` / ``fmi3SetDebugLogging`` call (FMPy:
``simulate_fmu(..., debug_logging=True)``).

.. dropdown:: What an FMI 3.0 importer can do next

    ``fmi3Discard`` keeps "the same state as before the call" (FMI 3.0.2,
    section 2.2.4). An importer may correct an input and repeat the step from
    the same communication point, and the result is the one an uninterrupted run
    with the corrected input gives. ``T_sur`` is a fixed parameter and cannot be
    corrected that way. An importer that does not try another approach must end
    the run, as the standard requires. ``fmi3Error`` answers illegal arguments
    (section 2.2.4) and ends the run: the instance is then terminated
    (section 2.3.1) and answers any further step with ``fmi3Error`` until it is
    reset. The adapter never uses ``earlyReturn`` to signal a refused step
    (section 4.2.1).

    PythonFMU3 (1.x) sets the ``earlyReturn``, ``eventHandlingNeeded`` and
    ``terminateSimulation`` arguments of ``fmi3DoStep`` to false for every step,
    refused or not. After a refused step it sets ``lastSuccessfulTime`` to the
    communication point the step started from; FMI leaves that value undefined
    after a discard or an error, so an importer should rely on the returned
    status instead. FMPy's ``simulate_fmu`` raises ``FMICallException`` for an
    FMI 3.0 discard or error.

.. dropdown:: What an FMI 2.0 importer sees

    A discarded step ends the run: PythonFMU reports ``fmi2Terminated`` with
    ``fmi2LastSuccessfulTime`` at the communication point of the refused step,
    and it offers no FMU-state restore to repeat the step from. FMPy's
    ``simulate_fmu`` then returns the result up to that point without raising;
    the log line gives the reason. PythonFMU has no ``fmi2Error`` path (it maps
    ``False`` to ``fmi2Discard`` and a Python exception to ``fmi2Fatal``), so an
    illegal step size is discarded as well.

.. container:: reference-links

   :doc:`API of the two adapters </api/support/integrations>`
   :doc:`Integrations <index>`
   :doc:`Host compatibility <compatibility>`
