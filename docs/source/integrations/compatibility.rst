.. role:: level
.. role:: level-fail
.. role:: level-blocked

==================
Host compatibility
==================

TMHP's FMUs and its EnergyPlus plugin run inside other programs. Each program
is tested level by level: it accepts the file (L0), runs it to the end (L1),
gives TMHP's own results (L2), handles a refused step and other step sizes
(L3), and gives the right results connected to another component (L4).

Host and path matrix
====================

.. list-table::
   :header-rows: 1
   :widths: 22 22 9 9 9 9 8 12
   :class: stack-narrow host-matrix

   * - Host
     - Path
     - L0 :level:`accepts`
     - L1 :level:`runs`
     - L2 :level:`same results`
     - L3 :level:`refusals`
     - L4 :level:`coupled`
     - Checked
   * - `FMPy <https://github.com/CATIA-Systems/FMPy>`_ 0.3.29
     - FMI 2.0 and 3.0, Linux and Windows
     - Pass
     - Pass
     - Pass
     - Pass
     - –
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__
   * - `fmusim <https://github.com/modelica/fmusim>`__ 0.18.0
     - FMI 2.0 and 3.0, Linux and Windows
     - Pass
     - Pass
     - Pass
     - Pass
     - –
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__
   * - `Simulink <https://www.mathworks.com/help/simulink/ref_extras/fmu.html>`_
       R2026b Update 3
     - FMI 2.0, Linux
     - Pass
     - Pass
     - Pass
     - Pass
     - –
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__
   * - Simulink R2026b Update 3
     - FMI 3.0, Linux
     - Pass
     - Pass
     - Pass
     - :level-fail:`Fail`
     - –
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__
   * - OMSimulator 2.1.3 of `OpenModelica <https://openmodelica.org/>`_ 1.26.3
     - FMI 2.0, Linux
     - Pass
     - Pass
     - Pass
     - Pass
     - –
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__
   * - OMSimulator 2.1.3
     - FMI 3.0, Linux
     - :level-blocked:`Blocked`
     - :level-blocked:`Blocked`
     - :level-blocked:`Blocked`
     - :level-blocked:`Blocked`
     - –
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__
   * - `Modelica Buildings Library
       <https://simulationresearch.lbl.gov/modelica/>`_ 14.0.0, in OMSimulator
     - FMI 2.0 FMU with the library's weather reader, Linux
     - Pass
     - Pass
     - Pass
     - –
     - Pass
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50433028081>`__
   * - EnergyPlus 24.2.0, 25.2.0, 26.2.0
     - :doc:`Python plugin <energyplus-python>`, Linux
     - Pass
     - Pass
     - Pass
     - –
     - Pass
     - `2026-12-19 <https://github.com/bet-lab/TMHP/actions/runs/50432176863>`__

*Blocked*: the host cannot run that level. A dash: that path is not judged at
the level. All runs are on x86-64. Each date links the CI run it was checked
in, whose job summaries and artifacts hold the receipts.

These paths have no result:

- **FMU import in EnergyPlus** (``ExternalInterface``) is not possible.
  EnergyPlus imports FMI 1.0 FMUs only, and TMHP ships FMI 2.0 and 3.0. Use the
  Python plugin.
- **Dymola** and **MATLAB** through ``pyenv`` have not been tested. They need a
  license the CI does not have; :ref:`manual-hosts` gives the procedure.
- **TRNSYS 18** has no official FMU import, and TMHP has no adapter for the
  Types that call Python (Type 169, Type 3157).

Compatibility levels
====================

.. list-table::
   :header-rows: 1
   :widths: 26 74
   :class: stack-narrow stack-term

   * - Level
     - What passes
   * - L0 Static conformance
     - The file is in a form the host accepts: FMI version, Co-Simulation
       interface, a binary for the platform, a valid ``modelDescription.xml``.
       In EnergyPlus, its own Python imports the plugin, and the plugin finds
       the objects of the IDF.
   * - L1 Load and run
     - The host loads the file, sets the parameters of the test and runs to the
       end without an error; EnergyPlus, also without a warning.
   * - L2 Numerical equivalence
     - The host's outputs equal what the same TMHP commit computes in Python on
       the same machine.
   * - L3 Contract behaviour
     - The host acts on a step the FMU refuses (:ref:`fmu-invalid-inputs`), and
       L2 also holds at communication steps of 60 s and 3600 s.
   * - L4 Coupled system
     - Connected to another component of the host, a weather reader or a plant
       loop, the inputs arrive in the right units and the outputs still equal
       TMHP's on those inputs.

Notes on each host
==================

.. list-table::
   :header-rows: 1
   :widths: 22 78
   :class: stack-narrow stack-term

   * - Host
     - What to know
   * - FMPy, fmusim
     - Every output equals TMHP's exactly. FMPy records no String outputs, so
       its results have no ``failure_reason``. On Linux, a process that runs the
       FMU in FMPy can crash at exit, after a complete run (:ref:`compat-fmpy`).
   * - Simulink
     - Use the FMI 2.0 archive where a refused step must end the run. With
       FMI 3.0, Simulink shows the FMU's message and runs on to the stop time,
       which fails L3. Start a new MATLAB session for every simulation: a second
       one in the same session crashes MATLAB (:ref:`compat-simulink`). The
       outputs differ from TMHP's by up to 2.1e-10 relative, in ``E_cmp``;
       where the difference arises has not been traced.
   * - OMSimulator
     - Use the FMI 2.0 archive: OMSimulator refuses the FMI 3.0 one
       ("Unsupported FMI version"). Set ``ref`` after ``oms_instantiate``; set
       before it, the FMU keeps the start value ``R290``. OMSimulator records no
       String outputs and writes its CSV results with 12 significant digits, so
       they differ from TMHP's by about 3e-12 relative. It can crash at exit,
       after a complete run (:ref:`compat-omsimulator`).
   * - Modelica Buildings
     - The library's reader gives the outdoor temperature in kelvin; convert it
       to °C for ``T0``. Over two days of Chicago TMY3 weather the outputs equal
       TMHP's on the inputs the FMU received, and the electric energy Modelica
       integrates equals theirs within 1e-6 relative.
   * - EnergyPlus plugin
     - The run is the design day of the :ref:`sample plant <ep-sample-idf>`.
       TMHP in Python repeats the solves the plugin made, one in each simulated
       hour. Over the day, the heat from the heat pump and the pump equals the
       heat the load takes out within 1 % (0.06 % measured).

How a host is tested
====================

Every FMU host runs the same scenarios: two winter days with morning and
evening hot-water draws at 900 s steps, six hours of the first day at 60 s and at
3600 s steps, and six hours in which one step carries an unusable humidity. A
comparator then checks the host's outputs against those of the same TMHP commit
in Python, with a tolerance of 1e-9 absolute plus 1e-9 relative.
:doc:`/contributing/host-protocol` gives the scenarios, the tolerances and the
format of the receipts, and :doc:`/contributing/host-tests` the commands to run
a host yourself, including the hosts the CI cannot run.
