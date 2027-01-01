.. index:: ! EnergyPlus

=================
EnergyPlus plugin
=================

TMHP's EnergyPlus plugin runs
:class:`~tmhp.AirSourceHeatPumpBoiler` (ASHPB) as the heat pump of a plant
loop, in place of an empirical performance curve. EnergyPlus keeps the
building, the schedules, the loop with any storage tank on it, the timestep
and the meters. TMHP answers each heating request with a
refrigerant-cycle-resolved steady state through
:meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady`, and reuses it when
the rounded inputs repeat. Only the ASHPB runs in EnergyPlus; run the other
models in Python.

The sample the CI runs (`tests/energyplus/plant.idf
<https://github.com/bet-lab/TMHP/blob/main/tests/energyplus/plant.idf>`__,
:ref:`ep-sample-idf`) is a plant loop held at 40 °C that serves a scheduled ``LoadProfile:Plant`` demand; it has
no water heater. Serving a storage tank such as ``WaterHeater:Mixed`` uses
the same component and the same plugin, but no CI run covers it.

.. _what-this-enables:

Compare refrigerants at one operating point
===========================================

To change the refrigerant, set the environment variable ``TMHP_ASHPB_REF``
before the run; the building and the plant loop stay the same. The plugin uses
a 15 kW ASHPB with each refrigerant's default settings. With outdoor air at
5 °C and 84% relative humidity and inlet water at 55 °C flowing at 3 kg/s, all
four refrigerants deliver the requested 8 kW.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="ep-example"></div>

.. list-table::
   :class: ep-point-data
   :header-rows: 1

   * - Refrigerant
     - Compressor (W)
     - Outdoor fan (W)
     - System power (W)
     - System COP
   * - R32
     - 3128.8
     - 116.4
     - 3245.2
     - 2.47
   * - R290
     - 3047.5
     - 111.6
     - 3159.1
     - 2.53
   * - R410A
     - 3280.7
     - 115.5
     - 3396.2
     - 2.36
   * - R1234yf
     - 3207.3
     - 115.4
     - 3322.7
     - 2.41

System COP divides the 8 kW by the combined power of the compressor and the
outdoor fan. These steady values do not predict seasonal performance.

Runtime contract
================

EnergyPlus runs the plugin in its own embedded CPython. ``pyenergyplus``
comes with the EnergyPlus installation, not from PyPI, and TMHP and its
native dependencies (CoolProp, NumPy, SciPy) must be built for that
interpreter: Python 3.12 for EnergyPlus 24.2, 25.2 and 26.2.

The plugin is verified with EnergyPlus 24.2.0, 25.2.0 and 26.2.0, the
official releases for Ubuntu 24.04 x86-64, run on Ubuntu 24.04 with
Python 3.12 (:doc:`compatibility`). The CI covers no other release or
platform; the actuator and internal-variable names the plugin looks up are
the ones of these releases.

1. Install TMHP into a Python 3.12 environment as a regular, not an
   editable, install. From a checkout:

   .. code-block:: bash

      uv sync --python 3.12 --locked --no-dev --no-editable

   Without a checkout, install it with pip
   (:doc:`/getting-started/installation`).

   An editable install reaches its source through a ``.pth`` file, which
   EnergyPlus does not read. With an editable install, name the checkout's
   ``src`` folder as a second search path.
2. Name the environment's ``site-packages`` folder in
   ``PythonPlugin:SearchPaths``. The environment's Python prints it with
   ``.venv/bin/python -c "import sysconfig; print(sysconfig.get_path('purelib'))"``;
   on Windows the interpreter is ``.venv\Scripts\python.exe``.
3. Run a plugin that only imports ``tmhp`` before the full model. A native
   wheel built for another Python, such as CoolProp's, can fail before the
   plant callback has logged anything.

IDF wiring
==========

The heat pump is a ``PlantComponent:UserDefined`` on the supply side of the
loop. Its two program-calling managers are Python plugins of TMHP.

.. drawing:: energyplus-wiring
   :name: energyplus-wiring
   :alt: The component ASHPB_UserDefined names two managers, TMHP Init and TMHP Sim. Each is the name of a PythonPlugin:Instance, with the class TmhpPlantInit or TmhpPlantSurrogate. The second class writes the global tmhp_E_cmp_J, which PythonPlugin:Variables declares and a Metered PythonPlugin:OutputVariable adds to the meter Electricity:Facility. PythonPlugin:SearchPaths names the site-packages folder with TMHP.

   The objects TMHP needs in the IDF. A thin line joins two fields that have
   to hold the same name.

:class:`~tmhp.integrations.energyplus_plugin.TmhpPlantInit` gives the plant
connection its design flow and capacity limits, so that EnergyPlus
dispatches load to it. At each plant call
:class:`~tmhp.integrations.energyplus_plugin.TmhpPlantSurrogate` reads the
loop, solves the cycle and sets the outlet.

* **Name of the component.** ``ASHPB_UserDefined``, or the name you set in
  ``TMHP_UD_NAME``.
* **Globals.** Declare ``tmhp_E_cmp_J`` for the electricity of the timestep.
  ``tmhp_E_cmp_W``, the same as power, is optional. An IDF that declares
  only the older global ``tmhp_E_cmp`` still gets the timestep energy there.
* **Weather.** Declare the outdoor temperature and humidity as
  ``Output:Variable`` objects. Without them the EnergyPlus command line does
  not keep the two values for the plugin.

.. code-block:: text

   Output:Variable, Environment, Site Outdoor Air Drybulb Temperature, Hourly;
   Output:Variable, Environment, Site Outdoor Air Relative Humidity, Hourly;

.. _ep-sample-idf:

The sample plant
----------------

`tests/energyplus/plant.idf
<https://github.com/bet-lab/TMHP/blob/main/tests/energyplus/plant.idf>`__
is a complete EnergyPlus 24.2 model: one winter design day at 7 °C, a plant
loop held at 40 °C by a scheduled set point, a variable-speed pump, the
TMHP component on the supply side and a scheduled ``LoadProfile:Plant`` on
the demand side. The CI runs it with EnergyPlus 24.2.0, 25.2.0 and 26.2.0.
The component and its two calling managers:

.. literalinclude:: ../../../tests/energyplus/plant.idf
   :language: text
   :start-at: PlantComponent:UserDefined, ASHPB_UserDefined, ,
   :end-at: TMHP Init, TMHP Sim;

The plugin objects:

.. literalinclude:: ../../../tests/energyplus/plant.idf
   :language: text
   :start-at: PythonPlugin:Instance, TMHP Init
   :end-at: Output:Meter, Electricity:Facility

``@SITE_PACKAGES@`` is the CI's placeholder for the search path of step 2 of
the runtime contract; write your environment's ``site-packages`` folder
there. For a later release, change the ``Version`` line too. Then run the
design day as the CI does:

.. code-block:: bash

   TMHP_PLUGIN_LOG="$PWD/plugin.log" energyplus -D -d out plant.idf

In PowerShell, set the variable in a line of its own:

.. code-block:: powershell

   $env:TMHP_PLUGIN_LOG = "$PWD\plugin.log"
   energyplus -D -d out plant.idf

.. _ep-meters:

Electricity on EnergyPlus meters
--------------------------------

A ``Summed`` or ``Averaged`` plugin output variable reports the energy or
power but adds it to no meter. The sample therefore also declares the
energy global as ``Metered``, with the resource type ``Electricity``, the
group ``Plant`` and the end use ``Heating``. EnergyPlus sums it like a
``Summed`` variable and adds it to ``Heating:Electricity``,
``Electricity:Plant`` and ``Electricity:Facility``. Without that
declaration the sample has no ``Heating:Electricity`` meter, and the plant
and facility meters hold only the pump's electricity. The end-use subcategory
(``TMHP`` in the sample) is optional. The CI checks each hour that
``Heating:Electricity`` equals the plugin's energy and that the plant and
facility meters equal it plus the pump's electricity.

Configuration
=============

The plugin reads its settings from environment variables, once, when
EnergyPlus loads it:

.. list-table::
   :header-rows: 1
   :widths: 35 21 44
   :class: stack-narrow stack-entry

   * - Variable
     - Default
     - Meaning
   * - ``TMHP_ASHPB_REF``
     - ``R290``
     - Refrigerant name.
   * - ``TMHP_ASHPB_CAPACITY``
     - ``15000``
     - Nominal heat-pump capacity, W.
   * - ``TMHP_ASHPB_PRESET``
     - Empty
     - Name of an equipment preset (:mod:`tmhp.equipment_presets`). Empty: the
       model's own defaults.
   * - ``TMHP_ASHPB_VDISP_CC``
     - Unset
     - Compressor displacement for the preset, cm³.
   * - ``TMHP_ASHPB_FAN_M3S``
     - Unset
     - Rated outdoor-fan air flow for the preset, m³/s.
   * - ``TMHP_UD_NAME``
     - ``ASHPB_UserDefined``
     - Name of the ``PlantComponent:UserDefined`` object.
   * - ``TMHP_LOOP_DESIGN_VDOT``
     - ``0.003``
     - Design flow of the loop, m³/s.
   * - ``TMHP_EPLUS_ECMP_ENERGY_GLOBAL``
     - ``tmhp_E_cmp_J``
     - Plugin global that receives the system's electricity over the
       timestep, J.
   * - ``TMHP_EPLUS_ECMP_POWER_GLOBAL``
     - ``tmhp_E_cmp_W``
     - Optional plugin global that receives the system's power, W.
   * - ``TMHP_PLUGIN_LOG``
     - Unset
     - File to which the plugin appends the log it prints.

When ``TMHP_ASHPB_PRESET`` is set, ``TMHP_ASHPB_VDISP_CC`` and
``TMHP_ASHPB_FAN_M3S`` are required, finite and positive. Otherwise they are
not used, but the plugin still reads them as numbers when it loads, so leave
them unset rather than empty.

.. dropdown:: What the plugin logs
   :name: ep-plugin-log

   Each line starts with its kind. A *heating call* is a plant call with a load
   request.

   .. list-table::
      :header-rows: 1
      :widths: 24 30 46
      :class: stack-narrow stack-term

      * - Line
        - When
        - Content
      * - ``[call …]``
        - The first 40 heating calls
        - The inputs and the result. The humidity is the one the solve used, or
          ``default`` for the model's own.
      * - ``[tally …]``
        - Every 5,000 heating calls
        - How many calls converged, the reasons of the others, and
          ``outdoor_RH_timesteps``: the zone timesteps with a heating call
          solved with the weather humidity (``weather``), with a reading above
          100% used as 100% (``clipped_to_100``) and with the model default
          (``default``).
      * - ``[outdoor RH final]``
        - Once, when the plugin's Python interpreter shuts down
        - The same counts for the whole run. A random id
          (``run <12 hex digits> (pid <process> #<n>)``) tells several runs in
          one process or one file apart.
      * - ``[replay]``
        - The first heating call of each simulated hour, for the first 24
          such hours
        - A JSON object with everything needed to repeat the call in native
          TMHP: the arguments of the solve, its results, and the heat and
          electricity handed to EnergyPlus, each float at full precision. The
          CI's smoke run repeats them and requires the same answers
          (``tests/energyplus/replay.py``).

   The humidity counts and the ``[replay]`` lines leave out warmup days. A
   zone timestep in which any call fell back to the default counts as
   ``default``. The interpreter shuts down at the end of the run for the
   EnergyPlus command line, and at the exit of the host program for a run
   started through the EnergyPlus Python API.

.. _why-this-uses-analyze-steady:

How one plant call works
========================

EnergyPlus integrates the loop, and any storage tank on it, over the
timestep. The plugin therefore asks the model for a steady answer with
``analyze_steady()`` and advances no tank of its own; the
:doc:`FMU <fmu>`, which owns its tank, uses ``step()``. Step through one
heating request to see what crosses the boundary.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="ep-seq"></div>

The plant solver repeats a call with the same inputs many times per timestep.
The plugin therefore keeps each answer under its rounded inputs: the two
temperatures to 0.1 °C, the request to 1 W, the flow to 0.0001 kg/s and the
humidity to 0.01 percentage point.

.. _ep-metered-power:

Metered electricity and delivered heat
--------------------------------------

The metered power is the **system total** ``E_tot`` of the solved cycle,
compressor plus outdoor fan. The heat handed to the plant loop and the metered
power always belong to the same operating state:

.. code-block:: text

   q_loop  = min(Q_cycle, load request, max(0, m_dot * cp * (TOUT_MAX - T_in)))
   E_meter = E_tot * q_loop / Q_cycle

``Q_cycle`` and ``E_tot`` are the heat and electricity of the solved, continuously
running cycle; ``q_loop / Q_cycle`` is the share of the timestep it runs.

* **A request without an operating point.** At its minimum speed the
  compressor can deliver more than a small request asks for. The model does
  not run it then: ``analyze_steady`` returns the off row
  (``failure_reason == "compressor_min_speed"``;
  :ref:`compressor-min-speed`), and the plugin hands the loop no heat and
  meters no electricity for that call. EnergyPlus's own controls, a scheduled
  load or a tank's thermostat, are the only on/off control: they keep asking,
  and the machine runs once a request has an operating point.
* **Outlet limit.** Heat that would push the outlet above ``TOUT_MAX`` is not
  delivered, and the electricity that would have produced it is not metered.
  An inlet at or above ``TOUT_MAX`` gets no heat, and no electricity is
  metered.

.. _ep-condenser-guard:

Condenser guard
---------------

When the solved condensing temperature is at or below the loop inlet
temperature (``failure_reason == "t_cond_below_t_in"``), no heat can flow
into the loop. The plugin then hands the loop no heat, meters no
electricity and sets the mass-flow actuator to zero, so that loop water
does not run through a component that would cool it. Each such call issues
an EnergyPlus warning naming the reason and the inlet, outdoor and
requested values, up to 5 per run; the fifth says that the rest are
suppressed. Any other row that delivers nothing, such as a request below
the minimum speed, keeps the requested flow and sets the outlet to the
inlet temperature.

Inputs and outputs
==================

The plugin reads four internal variables of plant connection 1 and two weather
outputs. It sets two actuators of that connection and the globals of the IDF.

.. list-table:: What the plugin reads
   :name: ep-inputs
   :header-rows: 1
   :widths: 36 18 46
   :class: stack-narrow stack-entry

   * - EnergyPlus value
     - Argument
     - Meaning
   * - Inlet Temperature
     - ``T_tank_w``
     - Loop water entering the component.
   * - Inlet Mass Flow Rate
     - ``m_dot_w``
     - Loop flow. At 0.05 kg/s or less the plugin takes the design flow.
   * - Inlet Specific Heat
     - None
     - Turns the delivered heat into the outlet temperature.
   * - Load Request
     - ``Q_ref_tank``
     - Heating request, up to ``TMHP_ASHPB_CAPACITY``. Below 1 W the component
       is off.
   * - Site Outdoor Air Drybulb Temperature
     - ``T0``
     - Air entering the outdoor coil.
   * - Site Outdoor Air Relative Humidity
     - ``RH_out``
     - For the frost correction, as a fraction.

.. list-table:: What the plugin sets
   :name: ep-outputs
   :header-rows: 1
   :widths: 36 18 46
   :class: stack-narrow stack-entry

   * - Actuator or global
     - Unit
     - Meaning
   * - Outlet Temperature
     - °C
     - Inlet temperature plus the heat put into the loop (``q_loop``, never
       more than the load request) divided by ``m_dot * cp``, at most
       ``TOUT_MAX`` (95 °C). When the inlet is already above it, the
       outlet equals the inlet.
   * - Mass Flow Rate
     - kg/s
     - The flow of the solve: the loop's, or the design flow when the loop has
       none yet. Zero without a load request and when the condenser guard
       trips.
   * - ``tmhp_E_cmp_J``
     - J
     - Timestep electricity of the whole system (compressor **and** outdoor
       fan), scaled to the heat delivered to the loop
       (``E_tot × q_loop / Q_cycle``; :ref:`ep-metered-power`).
       The name is kept for IDF compatibility.
   * - ``tmhp_E_cmp_W``
     - W
     - Optional: the same system power in watts.

**Invalid inputs.** A required value that is not finite is reported through
``issue_severe()``; the component is driven to a safe off state, and the
callback returns a non-zero status.

**Humidity.** The EPW format accepts relative humidity up to 110%, and
EnergyPlus passes such readings on unclipped; the plugin uses a reading from
100 to 110% as 100% (saturated air). Any other unusable reading (no handle, a
read flagged by EnergyPlus, a value that is negative, above 110% or not
finite) triggers one warning per plugin instance, and the solve uses the
model's default humidity, 84% for the standard frost correction. The
:ref:`log <ep-plugin-log>` counts how often that happened.

.. container:: reference-links

   :doc:`API of the plugin </api/support/integrations>`
   :doc:`Integrations <index>`
   :doc:`Host compatibility <compatibility>`
