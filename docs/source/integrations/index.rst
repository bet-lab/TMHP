============
Integrations
============

Only :class:`~tmhp.AirSourceHeatPumpBoiler` (ASHPB) runs inside another
program. In EnergyPlus, a Python plugin answers each heating request with
its :meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady`, and reuses the
result when the rounded inputs repeat; an FMI master calls its
:meth:`~tmhp.AirSourceHeatPumpBoiler.step` at each communication step through
an FMU. Run the other models in Python.

The adapters are optional. ``import tmhp`` loads none of them, and the FMU
tooling comes with the ``integrations`` extra.

.. _integrations-can-i:

Can I…?
========

.. list-table::
   :class: stack-narrow stack-term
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
   * - Run another TMHP model in EnergyPlus or as an FMU?
     - No. Run it in Python.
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

.. _model-core-and-adapter-seams:

How EnergyPlus and an FMI master run the ASHPB
==============================================

Every model runs directly in Python. EnergyPlus and an FMI master each
call a different method of the ASHPB. Choose a path to see which tool
supplies the inputs, which TMHP method runs and what the host receives.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="hero"></div>

The two paths differ in who advances the tank state:

.. _what-integrations-enable:
.. _which-path-should-i-use:

.. grid:: 1 2 2 2
    :gutter: 3

    .. grid-item-card:: EnergyPlus plugin
        :link: energyplus-python
        :link-type: doc

        EnergyPlus owns the plant loop and tank state; TMHP answers each
        heating request through ``analyze_steady()``.

        For an EnergyPlus model whose catalogue heat-pump curve you want to
        replace with a solved refrigerant cycle. The schedules, the timestep
        and the meters stay in EnergyPlus.

    .. grid-item-card:: FMU export
        :link: fmu
        :link-type: doc

        The FMU owns the tank state and advances it through ``step()``, one
        communication step at a time; the FMI master owns the schedule.

        For coupling the boiler to a plant, a controller or a building in
        another tool. There is one archive for FMI 2.0 and one for FMI 3.0.

So each path has one tank: EnergyPlus's in the first, the FMU's in the
second. Do not model the same tank in both.

.. _integration-vocabulary:

Terms
=====

An **EnergyPlus Python plugin** is a class derived from
``EnergyPlusPlugin``. EnergyPlus calls its methods at fixed points of a run,
from a Python interpreter inside EnergyPlus (`EnergyPlus Python Plugin
documentation
<https://bigladdersoftware.com/epx/docs/24-2/input-output-reference/group-python-plugins.html>`_).

**FMI**, the Functional Mock-up Interface, is a Modelica Association standard
for exchanging dynamic models between tools. An **FMU** (Functional Mock-up
Unit) is the packaged model: a ZIP archive with XML metadata and binaries.
TMHP exports *Co-Simulation* FMUs. The importing tool, the **FMI master**,
sets the inputs, calls ``do_step`` to advance the FMU by one communication
step, and reads the outputs (`FMI specification
<https://fmi-standard.org/docs/main/>`_).

**FMI 3.0** is a separate major version, not a container that includes
FMI 2.0 (`FMI 3.0.2 specification <https://fmi-standard.org/docs/3.0.2/>`_).
TMHP therefore ships two adapters over the same ``step()``
(:ref:`fmu-two-versions`).

.. _examples-of-fmu-host-workflows:
.. _fmu-hosts:

Programs that run the FMU
=========================

.. list-table::
   :header-rows: 1
   :widths: 30 46 24

   * - Program
     - Use with TMHP
     - Verified
   * - `FMPy <https://github.com/CATIA-Systems/FMPy>`_
     - Runs the FMU from Python: a first check, a parameter sweep, or a
       comparison with a native ``analyze_dynamic()`` run.
     - FMI 2.0 and 3.0, L0–L3 (Linux, Windows)
   * - `Simulink FMU block
       <https://www.mathworks.com/help/simulink/ref_extras/fmu.html>`_
     - Drives the heat pump from a controller model.
     - FMI 2.0; FMI 3.0 up to L2
   * - `OpenModelica / OMSimulator
       <https://openmodelica.org/doc/OpenModelicaUsersGuide/v1.26.3/omsimulator.html>`_
     - Couples the heat pump to Modelica hydronic loops, tanks, district
       plants or controllers.
     - OMSimulator, FMI 2.0
   * - `Modelica Buildings Library
       <https://simulationresearch.lbl.gov/modelica/>`_
     - Supplies the weather, the plant or the controls around the FMU, or a
       Modelica heat pump to compare it with.
     - Weather coupling (L4)
   * - `Dymola
       <https://www.3ds.com/products/catia/dymola/export-capabilities-interfacing-other-software>`_
     - As OpenModelica.
     - Not tested
   * - `Spawn of EnergyPlus
       <https://www.energy.gov/cmei/buildings/articles/spawn-energyplus-spawn>`_
       and `EnergyPlusToFMU
       <https://simulationresearch.lbl.gov/fmu/EnergyPlus/export/>`_
     - Couple the FMU to an EnergyPlus envelope that takes part in the same
       FMI co-simulation.
     - Not tested

The levels run from L0, the program accepts the file, to L4, the FMU gives
the right results connected to another component. :doc:`compatibility`
defines them and records what was run, on which version and when.

.. toctree::
   :maxdepth: 1
   :hidden:

   energyplus-python
   fmu
   compatibility
