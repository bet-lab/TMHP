===============================
Set up a model and read results
===============================

Use one ASHPB (air-to-water) to check a steady heating point and follow
the tank temperature over an hour. The optional :mod:`tmhp.configuration`
module groups constructor inputs by component and gives common results
short names with units. You can use either feature on its own.

Group inputs by component
=========================

Start with a 9 kW boiler. Set its thermostat to start charging below 55 °C
and stop at 65 °C. The example also sets the minimum compressor speed,
the rated water temperature rise and the tank height.

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler
   from tmhp.configuration import (
       Compressor, Controls, Equipment, HeatExchanger, Source, Tank,
       build_model, results,
   )

   boiler = build_model(
       AirSourceHeatPumpBoiler,
       equipment=Equipment(hp_capacity=9_000, ref="R290"),
       compressor=Compressor(rps_min=15.0),
       source=Source(outdoor_wet_coil=True),
       heat_exchanger=HeatExchanger(dT_w_rated=5.0),
       controls=Controls(T_tank_w_lower_bound=55.0, T_tank_w_upper_bound=65.0),
       tank=Tank(H=1.1),
       T_sup_w=12.0,
   )

The returned object is an ordinary :class:`~tmhp.AirSourceHeatPumpBoiler`.
All groups are optional. Each is a typed dictionary, so your editor can
suggest field names. Omitted fields keep the model's defaults. An explicit
``None`` reaches the constructor, which matters for limits such as
``T_dis_max``.

Pass other constructor options directly, as with the 12 °C mains water
temperature ``T_sup_w`` above. Specify each name once. Passing
``hp_capacity`` both in ``equipment`` and as a separate keyword raises
``TypeError``, as does giving an air-source model a river velocity.

The same groups work with the two space-conditioning models and the
three boilers. Choose fields that your model accepts. For example,
``Source(Ts=16.0, H_b=100.0)`` sets the ground temperature in °C and
borehole depth in metres on a ground-source model. On the WSHPB,
``H_b`` is the length of a submerged coil and ``v_river`` is the
water velocity in m/s. See :doc:`/api/configuration`
for the groups. Each model's API page gives every constructor argument
under its current name with its default, unit and meaning; for the boiler
above, see :meth:`~tmhp.AirSourceHeatPumpBoiler.__init__`.
:doc:`/getting-started/minimal-input` gives the default capacity,
refrigerant and rating point of each family.

Read a steady operating point
=============================

Request 6 kW of heat with 45 °C water and outdoor air at 12 °C. Check the
operating status before interpreting the COP.

.. code-block:: python

   row = boiler.analyze_steady(T_tank_w=45.0, T0=12.0, Q_ref_tank=6_000)
   point = results(row)
   print(row["hp_is_on"], row["failure_reason"])
   print(point.performance.system_cop, point.cycle.discharge_C)
   print(point.tank.heat_W, row["Q_ref_tank [W]"])

Both heat values come from ``Q_ref_tank [W]``. The discharge temperature is
``T_ref_cmp_out [°C]``. An absent key gives ``None``, so
``point.performance.indoor_heat_W`` is ``None`` on this boiler. A present
zero or NaN keeps its original meaning. See :doc:`/results/result-keys`
for the sign convention and :doc:`/results/index` for operating limits.

Follow a time series
====================

Simulate six ten-minute steps. Draw water at 1 L/min in the middle two
steps. The grouped fields return pandas Series with the frame's index.

.. code-block:: python

   import numpy as np

   dt = 600
   frame = boiler.analyze_dynamic(
       simulation_period_sec=3600,
       dt_s=dt,
       T_tank_w_init_C=50.0,
       dhw_usage_schedule=np.array([0, 0, 1, 1, 0, 0]) / 60_000,
       T0_schedule=np.full(6, 12.0),
   )
   run = results(frame)
   print(run.tank.temperature_C)
   print(run.keys(unit="W"))
   power = run.performance.power_W
   if power is not None:
       print("Electricity (kWh)", power.sum() * dt / 3_600_000)

.. chart:: run-chart
   :data: configured-hour
   :name: configured-hour-run
   :alt: The tank warms from 50 to 65 °C in two steps, falls to 60.8 °C during the draw and stays there. The compressor delivers 9 kW in the first step, 5.5 kW on average in the second and nothing after that.

   ``run.tank.temperature_C`` at the end of each step, and ``run.tank.heat_W`` and
   ``run.performance.power_W`` averaged over it.

The hour takes 0.80 kWh. The compressor reaches the upper limit of 65 °C partway
through the second step and stops, so the average of that step is lower. The draw
does not bring the tank down to 55 °C, and the compressor stays off.

``run.keys()`` lists all the original columns, including flags and
model-specific quantities. The unit filter matches the entire bracketed
unit, so ``"W"`` excludes ``"W/K"``. To see all temperatures together, use
``frame[list(run.keys(unit="°C"))]``. The last calculation integrates
step-average electrical power in watts over the six steps.

.. _parallel-runs:

Run cases in parallel
=====================

Spread many cases over processes, for example with
:class:`concurrent.futures.ProcessPoolExecutor`. A model can be sent to a
worker process, and the results are those of a run in sequence. Start the
workers while no thread solves a model: a process forked in the middle of a
solve refuses that model with a ``RuntimeError``.

Threads give no speed-up: the calculation is Python code, which runs in one
thread at a time. They are safe with one model per thread, each with its own
collector, PV array or battery. A model shared between threads solves one
call at a time, so its other callers wait. Do not change a shared model's
attributes while it solves.

TMHP does not touch ``sys.stdout`` or the warning filters during a solve.
pandas and SciPy can enter ``warnings.catch_warnings()``, and
:func:`tmhp.calibrate_compressor` does. That call changes the filters of every
thread unless Python runs with its context-aware warnings (3.14 and later), so
where threads overlap a warning can be lost or a filter can stay changed.
Processes are not affected.
