========================
EnergyPlus Python Plugin
========================

TMHP's EnergyPlus plugin runs
:class:`~tmhp.AirSourceHeatPumpBoiler` (ASHPB) as a
``PlantComponent:UserDefined`` surrogate. EnergyPlus still owns the
plant loop, timestep, load dispatch, and whatever the loop serves; TMHP
answers each heating request with a refrigerant-cycle-resolved steady
state through :meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady`, and
reuses it when the rounded inputs repeat.

The sample the CI runs (`tests/energyplus/plant.idf
<https://github.com/bet-lab/TMHP/blob/main/tests/energyplus/plant.idf>`__,
:ref:`ep-sample-idf`) is a plant loop held at 40 °C that serves a scheduled ``LoadProfile:Plant`` demand; it has
no water heater. Serving a storage tank such as ``WaterHeater:Mixed`` uses
the same component and the same plugin, but no CI run covers it.

Use this path when you have an EnergyPlus model and want the heat pump
to be more physical than an empirical catalogue curve fit, without
moving the whole building simulation out of EnergyPlus. Only the ASHPB
runs in EnergyPlus; run the other models in Python.

What EnergyPlus Python Plugins are
==================================

EnergyPlus Python Plugins are user-defined Python classes that inherit
from EnergyPlus's ``EnergyPlusPlugin`` base class and override named
methods for specific simulation calling points. In plugin mode,
EnergyPlus is still launched as a normal EnergyPlus simulation; it
starts an embedded Python interpreter and calls the plugin when the IDF
declares the relevant plugin instance and calling manager (`EnergyPlus
Python Plugin documentation
<https://bigladdersoftware.com/epx/docs/24-2/input-output-reference/group-python-plugins.html>`_).

The broader EnergyPlus Python API exposes functional, runtime, and data
exchange interfaces. The data exchange API is the part TMHP uses here:
it reads plant-loop values and writes actuators or plugin globals during
runtime callback methods (`EnergyPlus Python API
<https://energyplus.readthedocs.io/en/latest/api.html>`_).

For TMHP, this is a narrow and useful boundary. EnergyPlus keeps the
IDF, weather file, schedules, plant loop iteration, the demand the loop
serves, sizing, and reporting. The plugin only replaces the heat-pump
component response with a cycle-resolved steady solve, then returns
outlet temperature, mass-flow request, electricity, and diagnostics to
EnergyPlus.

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

.. code-block:: text

   EnergyPlus plant solver
       -> PythonPlugin:SearchPaths
       -> tmhp.integrations.energyplus_plugin
       -> AirSourceHeatPumpBoiler.analyze_steady()

Set it up in three steps:

1. Install TMHP into a Python 3.12 environment as a regular, not an
   editable, install. From a checkout:

   .. code-block:: bash

      uv sync --python 3.12 --locked --no-dev --no-editable

   EnergyPlus puts each search path at the front of ``sys.path`` but does
   not read the ``.pth`` files in it, and an editable install reaches the
   source only through such a file. With an editable install, name the
   checkout's ``src`` folder as a second search path.
2. Name the environment's ``site-packages`` folder in
   ``PythonPlugin:SearchPaths``. The environment's Python prints it with
   ``.venv/bin/python -c "import sysconfig; print(sysconfig.get_path('purelib'))"``.
3. Verify an import-only smoke plugin first. A wrong-ABI native wheel
   such as CoolProp can fail before the plant callback reaches useful
   logging.

What this enables
=================

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Workflow
     - Why the adapter matters
   * - Replace a catalogue curve
     - Keep the same EnergyPlus plant model, but substitute a
       refrigerant-cycle TMHP solve for an empirical heat-pump
       performance curve.
   * - Compare refrigerants in context
     - Run the same building and plant dispatch against different
       CoolProp-supported refrigerants without re-fitting component
       curves for every candidate.
   * - Preserve EnergyPlus reporting
     - Leave EnergyPlus responsible for meters, schedules, plant loop
       iteration, and custom output variables while TMHP exposes
       system energy, power, convergence and failure diagnostics.

Compare refrigerants at one operating point
-------------------------------------------

Set ``TMHP_ASHPB_REF`` before each run to change the refrigerant while
EnergyPlus keeps the same building and plant loop. The plugin uses
a 15 kW ASHPB with each refrigerant's default settings.

With outdoor air at 5 °C and 84% relative humidity and inlet water at
55 °C flowing at 3 kg/s, all four configurations deliver the requested
8 kW. System COP divides that heat rate by the combined compressor and
outdoor fan power. These steady values do not predict seasonal performance.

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
     - 3139.9
     - 118.6
     - 3258.5
     - 2.46
   * - R290
     - 3058.1
     - 113.7
     - 3171.8
     - 2.52
   * - R410A
     - 3291.8
     - 117.6
     - 3409.4
     - 2.35
   * - R1234yf
     - 3218.4
     - 117.5
     - 3335.9
     - 2.40

How one plant call works
========================

Before the run, ``TmhpPlantInit`` sets the design flow and capacity
limits. EnergyPlus then advances the plant loop and the demand it serves.
Step through one heating request to see how the plugin translates a
steady cycle result into actuator values and metered electricity.

.. raw:: html

   <div class="tmhp-diagram" data-diagram="ep-seq"></div>

The plugin memoizes the solve on rounded inputs, because the plant solver
re-calls it with identical inputs many times per timestep. Humidity is rounded
to the nearest 0.01 percentage point for both the cache key and the model input.
The plugin converts the heat put into the loop into the outlet-temperature actuator with
``T_out = T_in + q_loop / (mdot * cp)`` (see
:ref:`ep-metered-power` for how ``q_loop`` and the metered electricity follow
from the solved cycle).

IDF wiring
==========

The adapter expects one ``PlantComponent:UserDefined`` component and two
Python plugin managers:

.. list-table::
   :header-rows: 1
   :widths: 32 68

   * - EnergyPlus object
     - TMHP binding
   * - ``PlantComponent:UserDefined``
     - Default name ``ASHPB_UserDefined`` unless ``TMHP_UD_NAME`` is set.
   * - Initialization program-calling manager
     - :class:`tmhp.integrations.energyplus_plugin.TmhpPlantInit`
       sizes the plant connection so EnergyPlus can dispatch load.
   * - Simulation program-calling manager
     - :class:`tmhp.integrations.energyplus_plugin.TmhpPlantSurrogate`
       reads loop boundary values, solves TMHP, and writes actuators.
   * - ``PythonPlugin:Variables``
     - Declare ``tmhp_E_cmp_J`` for timestep energy. Optionally declare
       ``tmhp_E_cmp_W`` for system power in watts. An IDF that declares
       only the older global ``tmhp_E_cmp`` still gets the timestep energy
       there.

Declare the two weather variables as ``Output:Variable`` objects so the
EnergyPlus CLI exposes their handles to the plugin. The plugin requests both
variables on its first pass and sends weather-file humidity to the frost
correction automatically.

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

The plugin objects. ``@SITE_PACKAGES@`` is the CI's placeholder for the
search path of step 2 of the runtime contract; write your environment's
``site-packages`` folder there.

.. literalinclude:: ../../../tests/energyplus/plant.idf
   :language: text
   :start-at: PythonPlugin:Instance, TMHP Init
   :end-at: Output:Meter, Electricity:Facility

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
and facility meters hold only the pump's electricity. ``Metered`` needs the
resource type, the group and the end use; the end-use subcategory
(``TMHP`` in the sample) is optional. The CI checks each hour that
``Heating:Electricity`` equals the plugin's energy and that the plant and
facility meters equal it plus the pump's electricity.

Input / output boundary
=======================

The plugin reads only finite EnergyPlus boundary values before calling
TMHP. Invalid required inputs are reported through ``issue_severe()``, the plant
component is driven to a safe off state, and the callback returns a
non-zero status. The EPW format accepts relative humidity up to 110%, and
EnergyPlus passes such readings on unclipped; the plugin uses a reading from
100 to 110% as 100% (saturated air). A missing humidity handle, a read flagged
by EnergyPlus, or any other humidity value (negative, above 110%, not finite)
triggers one warning per plugin instance. The solve then uses the model's
default humidity (84% for the standard frost correction). The
``TMHP_PLUGIN_LOG`` file counts the zone timesteps with a heating dispatch
(warmup days excluded) solved with the weather humidity, with a reading used
as 100%, and with the default, so a run shows how much of it fell back to
84%.

.. list-table::
   :header-rows: 1
   :widths: 26 30 44

   * - Direction
     - Field
     - Meaning
   * - EnergyPlus -> TMHP
     - Inlet temperature
     - Plant Connection 1 inlet water temperature.
   * - EnergyPlus -> TMHP
     - Inlet mass flow rate
     - Current loop-side flow available to the user-defined component.
   * - EnergyPlus -> TMHP
     - Inlet specific heat
     - Loop fluid heat capacity used to convert heat rate to outlet
       temperature.
   * - EnergyPlus -> TMHP
     - Load request
     - Positive heating load request for the plant component.
   * - EnergyPlus -> TMHP
     - Outdoor drybulb temperature
     - Source-side air temperature ``T0`` for the ASHPB cycle solve.
   * - EnergyPlus -> TMHP
     - Outdoor relative humidity
     - ``Site Outdoor Air Relative Humidity`` in percent, converted to the
       fraction ``RH_out`` for the frost correction; 100 to 110% is used as
       100%.
   * - TMHP -> EnergyPlus
     - Outlet temperature actuator
     - Inlet temperature plus the heat put into the loop (``q_loop``, never
       more than the load request) divided by ``m_dot * cp``, at most
       ``TOUT_MAX`` (95 °C). When the inlet is already above it, the
       outlet equals the inlet.
   * - TMHP -> EnergyPlus
     - Mass-flow actuator
     - Requests design flow when load is present and EnergyPlus has not
       yet provided loop flow.
   * - TMHP -> EnergyPlus
     - ``tmhp_E_cmp_J``
     - Timestep electricity of the whole system (compressor **and** outdoor
       fan), scaled to the heat delivered to the loop
       (``E_tot × q_loop / Q_cycle``; :ref:`ep-metered-power`), in joules.
       The name is kept for IDF compatibility.
   * - TMHP -> EnergyPlus
     - ``tmhp_E_cmp_W``
     - Optional: the same system power in watts.

Configuration
=============

The adapter reads its configuration once at import from environment
variables:

.. list-table::
   :header-rows: 1
   :widths: 38 62

   * - Variable
     - Meaning
   * - ``TMHP_ASHPB_REF``
     - Refrigerant name. Default ``R290``.
   * - ``TMHP_ASHPB_CAPACITY``
     - Nominal heat-pump capacity in watts. Default ``15000``.
   * - ``TMHP_ASHPB_PRESET``
     - Name of an equipment preset (:mod:`tmhp.equipment_presets`). Default
       empty: the model's own defaults.
   * - ``TMHP_ASHPB_VDISP_CC``
     - Compressor displacement in cm³ for the preset. Required, finite and
       positive, when ``TMHP_ASHPB_PRESET`` is set; not used otherwise, but
       read as a number when the plugin loads, so leave it unset rather
       than empty.
   * - ``TMHP_ASHPB_FAN_M3S``
     - Rated outdoor-fan air flow in m³/s for the preset. Required, finite
       and positive, when ``TMHP_ASHPB_PRESET`` is set; not used otherwise,
       but read as a number when the plugin loads, so leave it unset rather
       than empty.
   * - ``TMHP_UD_NAME``
     - ``PlantComponent:UserDefined`` object name. Default
       ``ASHPB_UserDefined``.
   * - ``TMHP_LOOP_DESIGN_VDOT``
     - Design loop volume flow in ``m3/s``. Default ``0.003``.
   * - ``TMHP_EPLUS_ECMP_ENERGY_GLOBAL``
     - Plugin global receiving the timestep system electricity (``E_tot``) in
       joules. Default ``tmhp_E_cmp_J``.
   * - ``TMHP_EPLUS_ECMP_POWER_GLOBAL``
     - Optional plugin global receiving the delivered system power
       in watts. Default ``tmhp_E_cmp_W``.
   * - ``TMHP_PLUGIN_LOG``
     - Optional path for per-call and convergence-tally logging. Each logged
       solve reports the humidity used by the model, or ``default`` when the
       plugin falls back to the model's default. The tally line written every
       5,000 dispatched calls adds ``outdoor_RH_timesteps``: the zone
       timesteps with a heating dispatch (warmup days excluded) solved with
       the weather humidity (``weather``), with a reading above 100% used as
       100% (``clipped_to_100``), and with the model default (``default``).
       The same counts for the whole run are written once more as an
       ``[outdoor RH final]`` line when the plugin's Python interpreter shuts
       down: at the end of the run for the EnergyPlus command line, at the
       exit of the host program for a run started through the EnergyPlus
       Python API. The line names its run with a random id
       (``run <12 hex digits> (pid <process> #<n>)``), so several runs in one
       process or appended to one log file can be told apart. A zone timestep in which any call fell back to the default
       counts as ``default``. The first dispatched call of each simulated
       hour outside warmup, for the first 24 such hours (one design day),
       is also written as a ``[replay]`` line: a JSON object with the
       simulation time, the ``analyze_steady`` arguments of the solve the
       call used (on a cache hit, the solve that made the cached answer)
       and the results the plugin uses (``E_tot [W]``, ``E_cmp [W]``,
       ``Q_ref_tank [W]``, ``converged``, ``failure_reason``), and what
       the plugin used to hand the loop heat -- the load request capped at
       the nominal capacity, the inlet temperature, the flow it requested
       (the design flow when the inlet flow is at or below 0.05 kg/s) and the
       specific heat --
       with the heat and electricity that came of it (``Q_loop [W]``,
       ``E_meter [W]``; see :ref:`ep-metered-power`), each float at full
       precision. The CI's smoke run repeats both steps in native TMHP and
       requires the same answers (``tests/energyplus/replay.py``).

.. _ep-metered-power:

Metered electricity and delivered heat
======================================

The metered power is the **system total** ``E_tot`` of the solved cycle,
compressor plus outdoor fan. The heat handed to the plant loop and the metered
power always belong to the same operating state:

.. code-block:: text

   q_loop  = min(Q_cycle, load request, max(0, m_dot * cp * (TOUT_MAX - T_in)))
   E_meter = E_tot * q_loop / Q_cycle

``Q_cycle`` and ``E_tot`` are the heat and electricity of the solved, continuously
running cycle; ``q_loop / Q_cycle`` is the share of the timestep it runs.

* **A request without an operating point.** Each load request is searched for
  an operating point that delivers it; there is no minimum output set
  beforehand. A request none delivers -- the compressor at its minimum speed
  delivers more -- is not run: ``analyze_steady`` returns the off row
  (``failure_reason == "compressor_min_speed"``; :ref:`compressor-min-speed`
  and the *A request without an operating point* paragraph of
  :class:`~tmhp.AirSourceHeatPumpBoiler`), and the plugin hands the loop no
  heat and meters no electricity for that call. EnergyPlus's own plant
  controls -- a scheduled load, or a storage tank's thermostat -- keep asking;
  once a request has an operating point the machine runs at it continuously.
  No on/off averaging is done in the plugin or in the model, so the host's
  controls are the only on/off control.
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

Why this uses ``analyze_steady()``
==================================

EnergyPlus is already the dynamic simulation environment. It owns the
plant loop iteration, any storage tank on the loop, and the timestep
integration.
The plugin therefore asks TMHP for a steady component response:

.. code-block:: python

   result = hp.analyze_steady(
       T_tank_w=t_in,
       T0=t0,
       Q_ref_tank=q_target,
       m_dot_w=m_dot,
       RH_out=rh_out,
   )

The FMU adapter uses :meth:`~tmhp.AirSourceHeatPumpBoiler.step` instead
because the FMU owns its own dynamic state. Keeping those seams separate
prevents EnergyPlus tank state and FMU tank state from being mixed.

API reference
=============

The implementation API is documented at
:mod:`tmhp.integrations.energyplus_plugin`.
