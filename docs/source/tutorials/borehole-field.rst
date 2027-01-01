==========================
Configure a borehole field
==========================

Match the borehole field of a ground-source model to a real one: read the field
the model sizes by itself, describe your own, and see over a run whether it is
long enough. The examples use the GSHPB
(:class:`~tmhp.GroundSourceHeatPumpBoiler`). The GSHP
(:class:`~tmhp.GroundSourceHeatPump`) takes the same field
arguments with the same names and units, and makes the same 80 W/m check;
its default boreholes are 100 m deep instead of 200 m.

Read the default field
======================

.. code-block:: python

   from tmhp import GroundSourceHeatPumpBoiler

   model = GroundSourceHeatPumpBoiler()           # 8 kW, R290, no field arguments
   print(model.N_1, model.N_2, model.H_b)         # 1 1 200.0
   print(model.total_borehole_length)             # 200.0 [m]
   print(0.75 * model.hp_capacity / model.total_borehole_length)  # 30.0 [W/m]

With none of ``N_1``, ``N_2`` and ``H_b`` given, the model sizes the field
from ``hp_capacity`` in three steps:

1. The rated source-side heat is ``0.75 × hp_capacity``, the heat a machine
   with a COP of 4 takes from the ground.
2. The count of boreholes is the smallest number of 200 m boreholes that
   keeps that heat at or below 50 W per metre of borehole.
3. The boreholes are laid out on a near-square grid: ``N_1`` columns, the
   square root of the count rounded up, and ``N_2`` rows, the fewest that
   hold the count.

The 8 kW default takes 6,000 W from one 200 m borehole, 30 W/m. One borehole
serves up to 13.3 kW. At 14 kW the model needs 2 boreholes and builds a
2 × 1 field, at 30 kW it needs 3 and builds 2 × 2, and at 100 kW it needs 8
and builds 3 × 3: the field is a full grid, so it can have more boreholes
than the count. :ref:`gshpb-defaults` in the GSHPB theory lists the other
sizes that follow the capacity.

Describe your field
===================

Three views show what each length and count sets:

.. drawing:: borehole-field
   :name: borehole-field-arguments
   :alt: A borehole field from above, from the side and in a cut across one borehole. N_1 and N_2 count the boreholes along the two sides, B is the distance between neighbours, D_b the depth of the borehole tops, H_b the length of a borehole, r_b its radius, D_s the distance from its axis to the centre of a pipe, r_out and r_in the radii of the pipe.

   The arguments of a field, here with 3 × 2 boreholes. The lengths are the
   defaults, which the constructor takes in metres.

.. code-block:: python

   from tmhp import GroundSourceHeatPumpBoiler

   model = GroundSourceHeatPumpBoiler(
       hp_capacity=12_000,
       N_1=3,           # three boreholes in a row
       N_2=1,
       H_b=120.0,       # length of each borehole below D_b [m]
       B=7.0,           # spacing between neighbouring boreholes [m]
       D_b=2.0,         # buried depth, ground surface to borehole top [m]
       r_b=0.075,       # borehole radius [m]
       k_g=2.0,         # grout conductivity [W/(m·K)]
       k_s=2.6,         # ground conductivity [W/(m·K)]
       c_s=900.0,       # ground specific heat capacity [J/(kg·K)]
       rho_s=2_500.0,   # ground density [kg/m³]
       Ts=13.0,         # undisturbed ground temperature [°C]
   )
   print(model.n_boreholes, model.total_borehole_length)          # 3 360.0
   print(0.75 * model.hp_capacity / model.total_borehole_length)  # 25.0 [W/m]
   print(round(model.R_b, 3))                                     # 0.141 [m·K/W]

.. dropdown:: The thermal arguments and their defaults
   :name: thermal-arguments

   .. list-table:: Thermal arguments of the field
       :name: borehole-field-thermal-arguments
       :header-rows: 1
       :widths: 16 26 58

       * - Argument
         - Default
         - Meaning
       * - ``k_s``
         - 2.0 W/(m·K)
         - Thermal conductivity of the ground.
       * - ``Ts``
         - 16 °C
         - Undisturbed ground temperature, at which the borehole wall and the loop
           fluid start.
       * - ``c_s``
         - 800 J/(kg·K)
         - Specific heat capacity of the ground.
       * - ``rho_s``
         - 2,000 kg/m³
         - Density of the ground.
       * - ``k_g``
         - 1.5 W/(m·K)
         - Thermal conductivity of the grout.
       * - ``k_p``
         - 0.4 W/(m·K)
         - Thermal conductivity of the pipe wall.
       * - ``R_b``
         - computed
         - Effective borehole resistance between the mean loop fluid and the
           borehole wall [m·K/W].

Once you give any of ``N_1``, ``N_2`` and ``H_b``, the model uses the field
as given: a side you leave out has 1 borehole, and a depth you leave out is
200 m. ``GroundSourceHeatPumpBoiler(H_b=150.0)`` is one 150 m borehole at any
capacity.

Put the results of a thermal response test in ``k_s`` (ground conductivity),
``Ts`` (undisturbed temperature) and, when the test reports it, ``R_b`` (the
effective borehole resistance), which the model then uses at every loop flow.
Without ``R_b`` the model computes the resistance from the cross-section
(``r_b``, the U-tube, ``k_g``, ``k_p`` and ``k_s``) and the loop liquid at
the rated flow, as in the example.

The rated loop flow follows ``hp_capacity``, not the field, and the boreholes
share it equally. Many boreholes on a small machine leave each U-tube with a
laminar flow and a higher resistance. The constructor warns when the default
flow is laminar; give the flow of your loop as ``ground_flow_ref_lpm``
[L/min] (:doc:`/concepts/shared/ground-flow`).

Build a field that is not a rectangle of equal single U-tube boreholes
(other positions, mixed depths, double U-tubes, boreholes in series) with
:mod:`tmhp.borefield`; see :doc:`/concepts/shared/bore-fields`. Every
constructor argument, with the checks the constructor makes, is in the
:doc:`GSHPB API reference </api/models/gshpb>`.

Catch a field that is too small
===============================

The constructor checks a field you describe at the rated point. When the
rated source-side heat is more than 80 W per metre of borehole, it issues a
``UserWarning``. The default field never does, because it is sized for
50 W/m. The model still runs the field as given; the warning tells you what
temperatures to expect, which the next section shows.

.. dropdown:: Record the warning in a script

   A warning goes to the error stream, where it is easy to miss among the output of
   a script, and Python shows the same warning from the same line only once.
   Record the warnings, or turn them into errors with
   ``warnings.simplefilter("error", UserWarning)``.

   .. code-block:: python

      import warnings

      from tmhp import GroundSourceHeatPumpBoiler

      with warnings.catch_warnings(record=True) as caught:
          warnings.simplefilter("always")  # record it even if it was shown before
          # 8 kW on one 60 m borehole
          small = GroundSourceHeatPumpBoiler(N_1=1, N_2=1, H_b=60.0)
      print(caught[0].category.__name__)                             # UserWarning
      print(0.75 * small.hp_capacity / small.total_borehole_length)  # 100.0 [W/m]

   The message gives the load, 100 W per metre of the 1 × 60 m field, and two
   references: the warning limit of 80 W/m and the 50 W/m the default field is
   sized for.

Compare fields over a run
=========================

A field shows its effect over time. Run the same hot-water load on three
fields for four weeks: the default 200 m borehole, one of 100 m and one of
60 m, which is short enough to warn.

.. code-block:: python

   import numpy as np
   import pandas as pd

   from tmhp import GroundSourceHeatPumpBoiler

   dt_s = 3600                                       # hourly steps
   hour = np.arange(28 * 24) % 24                    # four weeks
   in_use = ((hour >= 6) & (hour < 9)) | ((hour >= 17) & (hour < 22))
   draw = np.where(in_use, 4e-3 / 60, 0.0)           # 4 L/min in m³/s
   inputs = dict(
       simulation_period_sec=len(draw) * dt_s,
       dt_s=dt_s,
       T_tank_w_init_C=55.0,
       dhw_usage_schedule=draw,
       T0_schedule=np.full(len(draw), 5.0),
   )

   runs = {}
   summary = {}
   for H_b in (200.0, 100.0, 60.0):
       model = GroundSourceHeatPumpBoiler(N_1=1, N_2=1, H_b=H_b)
       run = runs[H_b] = model.analyze_dynamic(**inputs)
       on = run["runtime_fraction [-]"]  # weights a step by the time it ran
       into_hp = (run["T_bhe_f_out_running [°C]"] * on).sum() / on.sum()
       summary[f"1 × {H_b:.0f} m"] = {
           "Into the heat pump, running [°C]": into_hp,
           "Heat to the tank [kWh]": run["Q_ref_tank [W]"].sum() * dt_s / 3.6e6,
           "Electricity [kWh]": run["E_tot [W]"].sum() * dt_s / 3.6e6,
           "COP [-]": run["Q_ref_tank [W]"].sum() / run["E_tot [W]"].sum(),
       }
   print(pd.DataFrame(summary).round(2))

.. chart:: run-chart
   :data: borehole-fields
   :name: borehole-fields-run
   :alt: Four weeks on boreholes of 200, 100 and 60 m. The wall falls from 16 °C to 13.3, 10.9 and 8.2 °C, most of it in the first days. The coldest loop liquid reaches 7.7, 1.8 and −5.0 °C, above its limit of −8 °C.

   Day by day, the wall temperature at midnight and the lowest temperature of the
   liquid that leaves the heat pump while it runs.

.. list-table:: 8 kW GSHPB, 4 L/min of hot water for 8 hours a day, four weeks in hourly steps
    :name: borehole-fields-result
    :header-rows: 1
    :widths: 40 20 20 20

    * - Result
      - 1 × 200 m
      - 1 × 100 m
      - 1 × 60 m
    * - Into the heat pump, running [°C]
      - 11.9
      - 7.1
      - 1.3
    * - Heat to the tank [kWh]
      - 1,588
      - 1,588
      - 1,588
    * - Electricity [kWh]
      - 588
      - 643
      - 715
    * - COP [-]
      - 2.70
      - 2.47
      - 2.22

The tank gets the same heat from every field, because the thermostat charges it at
``hp_capacity`` whatever the ground gives. The field changes the electricity:
9.5 % more on 100 m and 21.6 % more on 60 m than on 200 m.

- **The wall** (``T_bhe [°C]``) starts at ``Ts`` (16 °C) and falls as the ground
  gives up heat, fast at first and then more slowly. On a field half as long,
  each metre carries nearly twice the heat and the wall falls nearly twice as
  far below ``Ts``. In a field that only gives heat the decline goes on for
  years, so judge a field on a run of a year or more with your own load.
- **The liquid** loses twice on a short field: the wall is colder, and the drop
  from the wall to the liquid grows with the heat per metre
  (:doc:`/concepts/shared/ground-response`). The cycle evaporates against
  the liquid that enters the heat pump (``T_bhe_f_out_running [°C]``), so the
  COP falls.
- **The limit** is ``model.source_fluid.limit_C`` (−8.0 °C for the default 25 %
  ethylene glycol; see :ref:`source-fluid`). The coldest liquid is the one that
  leaves the heat pump (``T_bhe_f_in_running [°C]``). On a field small enough to
  reach the limit, the model reduces the duty
  (``capacity_binding == "source_fluid_freezing"``) and the tank can fall short
  (``Q_dhw_unmet [W]``).

.. dropdown:: What the columns of the loop liquid hold

   ``T_bhe_f_in [°C]``, ``T_bhe_f_out [°C]`` and their mean ``T_bhe_f [°C]`` are
   step means, which mix the running and the idle part of each step. The
   ``_running`` keys hold the fluid temperatures while the compressor runs and
   are NaN on a step in which it does not run (:doc:`/results/result-keys`).

   The runs include the heat capacity of the fluid, pipe and grout and the
   transit of the fluid through the U-tube, which ``borehole_dynamics=None``
   (the default) adds wherever the model can; ``borehole_dynamics=False`` gives
   the steady borehole. See *Dynamic borehole model* in
   :doc:`/concepts/shared/ground-response`.
