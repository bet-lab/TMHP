============
Integrations
============

Only :class:`~tmhp.AirSourceHeatPumpBoiler` (ASHPB) runs inside another
program. EnergyPlus calls its
:meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady` at each plant-solver call
through a Python plugin; an FMI master calls its
:meth:`~tmhp.AirSourceHeatPumpBoiler.step` at each communication step through
an FMU. For the other models, run ``analyze_steady()`` or
``analyze_dynamic()`` in Python.

The adapters are optional. ``import tmhp`` loads none of them, and the FMU
tooling comes with the ``integrations`` extra.

.. _integrations-can-i:

Can I…?
========

.. list-table::
   :header-rows: 1
   :widths: 38 62

   * - Question
     - Answer
   * - Run a TMHP heat pump inside EnergyPlus?
     - Yes, the ASHPB, as a ``PlantComponent:UserDefined`` through the Python
       plugin (:doc:`energyplus-python`). Verified with EnergyPlus 24.2.0,
       25.2.0 and 26.2.0 on Ubuntu 24.04 x86-64; the embedded Python of each
       release is 3.12.
   * - Start from a working EnergyPlus model?
     - Yes. `tests/energyplus/plant.idf
       <https://github.com/bet-lab/TMHP/blob/main/tests/energyplus/plant.idf>`__
       is the design-day plant the CI runs (:ref:`ep-sample-idf`).
   * - Import a TMHP FMU into EnergyPlus?
     - No. EnergyPlus imports FMI 1.0 FMUs only, and TMHP ships FMI 2.0 and
       3.0. Use the Python plugin.
   * - Run ASHP, GSHPB, GSHP or WSHPB in EnergyPlus or as an FMU?
     - No. Run ``analyze_dynamic()`` in Python.
   * - Serve a storage tank such as ``WaterHeater:Mixed`` from the plugin?
     - The same component and plugin serve it, but no CI run covers a tank:
       the sample plant serves a scheduled ``LoadProfile:Plant``.
   * - Put the heat pump's electricity on EnergyPlus meters?
     - Yes. Declare a ``Metered`` plugin output variable
       (:ref:`ep-meters`).
   * - Run the FMU on a machine without Python?
     - No. Install Python, TMHP and its dependencies on every machine that
       runs the FMU (:ref:`fmu-runtime-contract`).
   * - Run the FMU on macOS?
     - The FMI 3.0 archive, yes: it carries macOS x86-64 and arm64
       binaries. The FMI 2.0 archive carries Linux and Windows x86-64 only.
   * - Change the FMU's tank or set points?
     - No. The FMU takes the refrigerant, capacity, initial tank
       temperature, surrounding temperature and an equipment preset; the
       rest are the model's defaults (:ref:`fmu-fixed-settings`).
   * - Use the FMU in Simulink or OpenModelica?
     - Yes. Simulink runs both FMI versions and OMSimulator runs FMI 2.0
       (:doc:`compatibility`). Dymola has not been tested.
   * - Call TMHP from MATLAB?
     - Through ``pyenv``, with TMHP installed with the ``integrations``
       extra. This path has not been tested (:doc:`compatibility`).

Model core and adapter seams
============================

Every model can be used directly in Python through its ``analyze_steady()``
and ``analyze_dynamic()`` methods. The two adapters reach the ASHPB through
two different methods.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="hero"></div>

Choose a path to see which tool supplies the inputs, which TMHP
method runs and what the host receives. The two external adapters
differ in who advances the tank state.

- The **EnergyPlus** path enters through :meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady`.
  EnergyPlus already owns the plant loop, the storage tank, the timestep, and
  the meters, so the plugin only needs a *steady* answer for the current
  conditions.
- The **FMI** path enters through :meth:`~tmhp.AirSourceHeatPumpBoiler.step`.
  Here the FMU owns the dynamic tank state and advances it one communication
  step at a time, while the master owns the schedule.

Keeping those seams separate is deliberate: it stops an EnergyPlus tank and an
FMU tank from ever being mistaken for one another.

What integrations enable
========================

.. grid:: 1 2 2 3
    :gutter: 3

    .. grid-item-card:: Keep EnergyPlus as the building model

        Replace an empirical plant component with a TMHP steady
        refrigerant-cycle solve while EnergyPlus still owns the IDF,
        schedules, plant loop, and reporting.

    .. grid-item-card:: Export the heat pump as a reusable FMU

        Package the ASHPB's dynamic ``step()`` behind FMI
        variables so a co-simulation master can set weather and DHW draw
        inputs and read power, heat, COP, tank temperature, and diagnostics.

    .. grid-item-card:: Connect to other simulation ecosystems

        Use the ASHPB FMU in Python smoke tests, Modelica-based
        plant and controls studies, Simulink controller workflows, or
        composite FMU co-simulation while keeping the cycle physics in TMHP.

Two adapter paths are supported:

.. grid:: 1 2 2 2
    :gutter: 3

    .. grid-item-card:: EnergyPlus Python Plugin
        :link: energyplus-python
        :link-type: doc

        Use TMHP as a ``PlantComponent:UserDefined`` surrogate. EnergyPlus
        owns the plant loop and tank state; TMHP answers each plant-solver
        call through ``analyze_steady()``.

    .. grid-item-card:: FMI FMU
        :link: fmu
        :link-type: doc

        Export the ASHPB's dynamic ``step()`` as a
        co-simulation FMU with explicit input, output, unit, and diagnostic boundaries.
        TMHP provides separate FMI 2.0 and FMI 3.0 artifacts.

Integration vocabulary
======================

**EnergyPlus** is a whole-building energy simulation program. Its Python
Plugin interface lets EnergyPlus call user-defined Python classes at specific
points during a run; a plugin is just a class derived from
``EnergyPlusPlugin`` whose overridden methods decide when EnergyPlus calls
your code (`EnergyPlus Python Plugin documentation
<https://bigladdersoftware.com/epx/docs/24-2/input-output-reference/group-python-plugins.html>`_).
TMHP uses that mechanism to answer a plant-component request without moving
the building model out of EnergyPlus.

**FMI**, the Functional Mock-up Interface, is a Modelica Association standard
for exchanging dynamic models between tools. An **FMU** (Functional Mock-up
Unit) is the packaged model: a ZIP archive with XML metadata, binaries, and
source exposed through the FMI API. FMI defines several interface types; TMHP
exports *Co-Simulation* FMUs, where the importing tool sets scalar inputs,
calls ``do_step``, and reads scalar outputs (`FMI specification
<https://fmi-standard.org/docs/main/>`_).

**FMI 3.0** is a separate major version, not a container that automatically
includes FMI 2.0. The 3.0 specification adds features such as Scheduled
Execution, clocks, early return, and array variables (`FMI 3.0.2 specification
<https://fmi-standard.org/docs/3.0.2/>`_). TMHP therefore ships two adapters
over the ASHPB's ``step()`` — see :doc:`fmu` for how they differ.

The reason this matters is reach. The FMI project's tools catalog covers
hundreds of FMI-capable tools (`FMI tools <https://fmi-standard.org/tools/>`_),
and a 2025 project note reported 250 listed tools, including 178
Co-Simulation importers (`FMI tools milestone
<https://fmi-standard.org/news/2025-07-14-fmi-supported-by-250-tools/>`_).
Actual compatibility still depends on the importer and on the Python runtime
that TMHP's PythonFMU-based package needs, but the boundary is the standard
FMI one rather than a TMHP-specific protocol.

Which path should I use?
========================

Use :doc:`energyplus-python` when EnergyPlus already owns the plant loop,
schedule, and tank objects, and you want TMHP to replace an empirical
heat-pump curve with a refrigerant-cycle-resolved answer.

Use :doc:`fmu` when an FMI master should own the co-simulation schedule and
TMHP should advance the ASHPB's tank state across each communication
step. This path is best for tool-to-tool coupling, and for comparing the same
dynamic boundary against native Python ``analyze_dynamic()`` runs.

Examples of FMU host workflows
==============================

.. list-table::
   :header-rows: 1
   :widths: 24 30 30 16

   * - Host ecosystem
     - Why it matters
     - Example use with TMHP
     - Verified
   * - `Modelica Buildings Library
       <https://simulationresearch.lbl.gov/modelica/>`_
     - LBNL's Buildings library provides dynamic models for building,
       district-energy, HVAC, storage, and control systems, and its
       project materials explicitly cover Spawn/EnergyPlus coupling.
     - Use a Modelica plant and controls model around a TMHP heat-pump
       FMU, or compare TMHP against a Modelica heat-pump model in a
       district-energy study.
     - Weather coupling (L4)
   * - `Spawn of EnergyPlus
       <https://www.energy.gov/cmei/buildings/articles/spawn-energyplus-spawn>`_
       and `EnergyPlusToFMU
       <https://simulationresearch.lbl.gov/fmu/EnergyPlus/export/>`_
     - Spawn combines EnergyPlus loads/envelope with Modelica controls
       through FMI-based co-simulation; EnergyPlusToFMU exports
       EnergyPlus as an FMU for co-simulation.
     - Co-simulate an EnergyPlus envelope FMU with a TMHP heat-pump FMU
       and a supervisory controller, keeping each domain in the tool that
       models it best.
     - Not tested
   * - `OpenModelica / OMSimulator
       <https://openmodelica.org/doc/OpenModelicaUsersGuide/v1.26.3/omsimulator.html>`_
       and `Dymola
       <https://www.3ds.com/products/catia/dymola/export-capabilities-interfacing-other-software>`_
     - Modelica tools can import/export FMUs and build composite
       co-simulation models that mix Modelica and non-Modelica
       submodels.
     - Put TMHP's cycle-resolved ASHPB FMU next to Modelica hydronic loops,
       tanks, district plants, or controllers.
     - OMSimulator, FMI 2.0
   * - `FMPy <https://github.com/CATIA-Systems/FMPy>`_
     - FMPy is a Python library and GUI for inspecting and simulating
       FMUs across FMI major versions, including Co-Simulation FMUs.
     - Run local smoke tests, parameter sweeps, notebooks, and regression
       comparisons between FMU output and native TMHP Python output.
     - FMI 2.0 and 3.0, L0–L3 (Linux, Windows)
   * - `Simulink FMU block
       <https://www.mathworks.com/help/simulink/ref_extras/fmu.html>`_
     - Simulink can import FMUs and run Co-Simulation FMUs as external
       components in controller-oriented models.
     - Couple TMHP to controller prototypes or hardware-in-the-loop style
       experiments while keeping the heat-pump physics in the FMU.
     - FMI 2.0; FMI 3.0 up to L2

Which hosts have been verified, at which level and how, is recorded on
:doc:`compatibility`.

.. toctree::
   :maxdepth: 1
   :hidden:

   energyplus-python
   fmu
   compatibility
