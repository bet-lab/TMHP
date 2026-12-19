==========================
Configure a borehole field
==========================

Match the borehole field of a ground-source model to a real one. Read the
field the model sizes from the heat pump's capacity, describe your own
field, and compare what the field changes over a run. This page assumes you
have run a ground-source model with its defaults (:doc:`/getting-started/minimal-input`). The examples
use the GSHPB (:class:`~tmhp.GroundSourceHeatPumpBoiler`). The GSHP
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

Give the geometry of the field and the properties of the ground. The units,
in brackets, are those of the constructor's docstring:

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

.. list-table:: Field arguments of GSHPB and GSHP
    :header-rows: 1
    :widths: 18 12 16 54

    * - Argument
      - Unit
      - Default
      - Meaning
    * - ``N_1``, ``N_2``
      - –
      - sized from ``hp_capacity``
      - Boreholes along the two sides of the rectangular field.
    * - ``H_b``
      - m
      - 200 (GSHP: 100)
      - Length of each borehole below ``D_b``.
    * - ``B``
      - m
      - 6
      - Distance between neighbouring boreholes, the same along both sides.
    * - ``D_b``
      - m
      - 0
      - Buried depth: from the ground surface to the top of each borehole.
    * - ``r_b``
      - m
      - 0.08
      - Borehole radius.
    * - ``r_out``, ``r_in``
      - m
      - 0.016, 0.013
      - Outer and inner radius of each U-tube pipe.
    * - ``D_s``
      - m
      - 0.025
      - Shank spacing: half the distance between the centres of the two
        U-tube legs.
    * - ``k_p``
      - W/(m·K)
      - 0.4
      - Thermal conductivity of the pipe wall.
    * - ``k_g``
      - W/(m·K)
      - 1.5
      - Thermal conductivity of the grout.
    * - ``R_b``
      - m·K/W
      - computed
      - Effective borehole resistance between the mean loop fluid and the
        borehole wall.
    * - ``k_s``
      - W/(m·K)
      - 2.0
      - Thermal conductivity of the ground.
    * - ``c_s``
      - J/(kg·K)
      - 800
      - Specific heat capacity of the ground.
    * - ``rho_s``
      - kg/m³
      - 2,000
      - Density of the ground.
    * - ``Ts``
      - °C
      - 16
      - Undisturbed ground temperature. The borehole wall and the loop fluid
        start at it.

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
:mod:`tmhp.borefield`; see *Bore fields and pipe configurations* in
:doc:`/concepts/shared/ground-response`. Every constructor argument, with the
checks the constructor makes, is in the :doc:`GSHPB API reference
</api/models/gshpb>`.

Catch a field that is too small
===============================

The constructor checks a field you describe at the rated point. When the
rated source-side heat is more than 80 W per metre of borehole, it issues a
``UserWarning``. The default field never does, because it is sized for
50 W/m.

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
sized for. A warning goes to the error stream, where it is easy to miss among
the output of a script, and Python shows the same warning from the same line only
once. Record the warnings as above, or turn them into errors with
``warnings.simplefilter("error", UserWarning)``. The model still runs the
field as given; the warning tells you what temperatures to expect, which the
next section shows.

Compare fields over a run
=========================

A field shows its effect over time. Run the same hot-water load on three
fields for four weeks: the default 200 m borehole, one of 100 m and the
60 m borehole of the previous section, which warns again.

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

   summary = {}
   for H_b in (200.0, 100.0, 60.0):
       run = GroundSourceHeatPumpBoiler(N_1=1, N_2=1, H_b=H_b).analyze_dynamic(**inputs)
       on = run["runtime_fraction [-]"]  # weights a step by the time it ran
       into_hp = (run["T_bhe_f_out_running [°C]"] * on).sum() / on.sum()
       summary[f"1 × {H_b:.0f} m"] = {
           "Wall after 1 week [°C]": run["T_bhe [°C]"].iloc[7 * 24 - 1],
           "Wall after 4 weeks [°C]": run["T_bhe [°C]"].iloc[-1],
           "Into the heat pump, running [°C]": into_hp,
           "Coldest loop fluid [°C]": run["T_bhe_f_in_running [°C]"].min(),
           "Heat to the tank [kWh]": run["Q_ref_tank [W]"].sum() * dt_s / 3.6e6,
           "Electricity [kWh]": run["E_tot [W]"].sum() * dt_s / 3.6e6,
           "COP [-]": run["Q_ref_tank [W]"].sum() / run["E_tot [W]"].sum(),
       }
   print(pd.DataFrame(summary).round(2))

Rounded, the summary reads:

.. list-table:: 8 kW GSHPB, 4 L/min of hot water for 8 hours a day, four weeks in hourly steps
    :header-rows: 1
    :widths: 40 20 20 20

    * - Result
      - 1 × 200 m
      - 1 × 100 m
      - 1 × 60 m
    * - Wall after 1 week [°C]
      - 13.8
      - 11.7
      - 9.4
    * - Wall after 4 weeks [°C]
      - 13.3
      - 10.9
      - 8.2
    * - Into the heat pump, running [°C]
      - 11.9
      - 7.1
      - 1.3
    * - Coldest loop fluid [°C]
      - 7.7
      - 1.8
      - −5.1
    * - Heat to the tank [kWh]
      - 1,588
      - 1,588
      - 1,588
    * - Electricity [kWh]
      - 587
      - 642
      - 714
    * - COP [-]
      - 2.71
      - 2.47
      - 2.22

What to read in it:

- **Heat to the tank is the same on every field.** The thermostat charges the
  tank at ``hp_capacity`` whatever the ground gives, so the field changes the
  electricity: 9.5 % more on 100 m and 21.7 % more on 60 m than on 200 m.
- ``T_bhe [°C]`` **is the borehole wall temperature.** It starts at ``Ts``
  (16 °C) and falls as the ground around the borehole gives up heat, fast at
  first and then more slowly. On a field half as long, each metre carries
  nearly twice the heat and the wall falls nearly twice as far below ``Ts``.
  In a field that only gives heat the decline goes on for years, so judge a
  field on a run of a year or more with your own load.
- ``T_bhe_f_out_running [°C]`` **is the temperature of the fluid entering the
  heat pump** while the compressor runs, the fluid the cycle evaporates
  against. Once the borehole has settled, the mean loop fluid sits below the
  wall by the effective borehole resistance times the heat per metre,
  :math:`\bar T_f = T_b - q' R_b^*`; after each start and stop the difference
  between the fluid and the wall takes a while to reach that value, because
  the borehole holds heat (:doc:`/concepts/shared/ground-response`). So a
  short field loses twice, with a colder wall and a larger drop from the wall
  to the fluid. The colder source lowers the COP.
- ``T_bhe_f_in_running [°C]`` **is the temperature of the coldest fluid**,
  leaving the heat pump. Keep it above the operating limit of the loop liquid,
  ``model.source_fluid.limit_C`` (−8.0 °C for the default 25 % ethylene
  glycol; see :ref:`source-fluid`). On a field small enough to reach it, the
  model reduces the duty (``capacity_binding == "source_fluid_freezing"``)
  and the tank can fall short (``Q_dhw_unmet [W]``).

``T_bhe_f_in [°C]``, ``T_bhe_f_out [°C]`` and their mean ``T_bhe_f [°C]`` are
step means, which mix the running and the idle part of each step. The
``_running`` keys hold the fluid temperatures while the compressor runs and
are NaN on a step in which it does not run (:doc:`/results/result-keys`).

The runs include the heat capacity of the fluid, pipe and grout and the
transit of the fluid through the U-tube, which ``borehole_dynamics=None``
(the default) adds wherever the model can; ``borehole_dynamics=False`` gives
the steady borehole. See *Dynamic borehole model* in
:doc:`/concepts/shared/ground-response`.
