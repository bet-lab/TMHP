Ground-loop flow
================

GSHP and GSHPB run the ground loop at a constant flow by default.
``ground_flow_control="optimal_power"`` makes the model choose, at every operating point, the loop
flow that needs the least electricity for the requested load. This pays when the loop carries more
flow than the load needs. A loop at the default rated flow gains about 1 %.

When to let the model choose
----------------------------

- **Worth it** for a loop with a generous rated flow, above all at part load. With 80 L/min for an
  8 kW GSHP, the model chooses 37 L/min at a load of 4 kW and saves 11.5 % of the electricity; at 8 kW
  it chooses 58 L/min and saves 1.8 %.
- **Little to gain** at the default rated flow (:ref:`gshp-defaults`), 28.7 L/min for the same
  machine: 0.4 % at 4 kW, where the model chooses 22.5 L/min, and 1.2 % at 8 kW. The choice at 8 kW is
  the upper search limit, 1.2 times the rated flow, and a larger constant flow does the same.
- **Slower.** Each operating point is solved for about 20 flows instead of one.
- **Not available** for a field attached from :doc:`bore-fields`, whose resistance holds for one
  flow.

Power against flow
------------------

.. chart:: xy-chart
   :data: ground-flow-power
   :name: ground-flow-power-chart
   :alt: Electricity of a ground-source heat pump against loop flow from 16 to 96 L/min, as the difference from 80 L/min, for loads of 4, 5 and 8 kW. The total has a flat minimum at 37, 43 and 58 L/min. Below it compressor power rises, above it pump power rises. The borehole resistance falls steeply up to about 25 L/min and little above.

   The machine of the example below, with a rated flow of 80 L/min. The axis ends at the search
   limits, 0.2 and 1.2 times that flow; the dotted line is the flow the model chooses. The total
   includes the indoor fan, whose power changes by less than 1 W.

The minimum is flat: at 5 kW every flow between 34 and 48 L/min needs at most 1 % more than the best
one. A larger load moves it to a higher flow, and makes too little flow expensive. Below about
22 L/min the four pipes turn laminar, and the borehole resistance reaches 0.28 m·K/W at 16 L/min
against 0.17 at 40.

What is minimised, and what is held fixed
-----------------------------------------

The objective is the electrical power at the same delivered load: compressor, ground pump and indoor
fan for GSHP (``E_tot [W]``), compressor and ground pump for GSHPB. Everything else about the loop
is fixed unless you let it follow the flow, one part at a time:

.. list-table::
    :header-rows: 1
    :widths: 24 30 46

    * - Part
      - By default
      - Following the flow
    * - Flow
      - constant
      - ``ground_flow_control="optimal_power"``, or ``ground_flow_lpm`` in a call of
        ``analyze_steady``
    * - Pump power
      - fixed, ``E_pmp``
      - pressure loss of the pipes: ``hydraulic_pump=True``, always on with ``optimal_power``
    * - Exchanger conductance
      - rated value
      - ``variable_ground_hx_UA=True``
    * - Borehole resistance
      - rated value
      - ``variable_Rb=True``

.. important::

   Compare controls with the same settings. ``optimal_power`` alone also replaces the fixed pump
   power, 171 W for this 8 kW unit, by the pressure loss of the borehole pipes, 14 W at 40 L/min.
   Set ``hydraulic_pump=True`` and the two ``variable_…`` options in both runs, and give the loss of
   the exchanger, header and valves as ``dp_aux_ref``: it is zero by default.

``ground_flow_control="constant"`` runs the loop at ``ground_flow_constant_lpm``
(by default ``ground_flow_ref_lpm``) of the loop liquid ``source_fluid``, 25 %
ethylene glycol by default. With ``ground_flow_lpm`` a call sets the flow itself and skips the
search; the curves above are such calls.

Source temperature
    Give ``T_bhe_wall`` to hold the borehole wall and let the flow change the fluid. Without it the
    coupled GSHP solver takes the wall temperature the model has at that moment (``Ts`` at first).
    The default GSHP solver keeps its present fluid temperature, and GSHPB keeps ``T_source``; the
    borehole resistance then changes the wall temperature they report and not the cycle.

Loop liquid
    The pump pressure loss, the loop-temperature closure and part of ``variable_Rb`` use the
    properties of water whatever ``source_fluid`` is (:ref:`details <ground-flow-modules>`).

The search limits, the shares of the exchanger resistance and their flow exponents are modelling
assumptions. The coupled model is not validated against field measurements.

Feasibility and reporting
-------------------------

Read ``converged``, ``hx_feasible`` and ``failure_reason`` before a result. A row that is off has
zero delivered heat, flow and power and a COP of NaN: leave it out of plots and savings. Where the
ground exchanger is too small for the request, the coupled mode switches the row off
(``failure_reason`` is ``"ground_hx_capacity_insufficient"``), and the default mode looks for a
smaller duty (``capacity_clamped`` is ``"max"``).

The result key ``dV_bhe_f [m3/s]`` is the same flow as ``ground_flow [m3/s]``; ``ground_flow_ratio``
is that flow over the rated flow. ``ground_flow_at_min`` and ``ground_flow_at_max`` say that the flow
lies at a limit of the search.

.. dropdown:: When the ground exchanger is too small
   :name: ground-exchanger-too-small

   * In the coupled mode, and with a prescribed ``ground_flow_lpm``, neither model
     reduces the duty. The row is off with ``ground_hx_capacity_insufficient``,
     distinct from the compressor's limits. It keeps what the attempt found: ``hx_feasible`` is
     false, ``ground_flow_ratio`` is NaN, and ``Q_HX_available [W]`` and ``Q_ref_required [W]`` are
     the heat the exchanger offered and the heat the cycle required.
   * In the default mode both models search for a smaller duty the exchanger
     carries. Where the search finds one, the row runs at it, with
     ``capacity_clamped="max"`` and that duty in
     ``Q_max [W]``; the duty need not be the largest one that runs. GSHPB names
     the limit as ``capacity_binding="source_heat_exchanger"``; GSHP reports
     ``capacity_binding="cycle"``. Where the search finds none, the row is off: GSHP reports
     ``ground_hx_capacity_insufficient`` and GSHPB ``hx_not_converged``. Both
     then report ``hx_feasible`` true, the flow ratio zero, those heats zero and
     the capacity ratio NaN.

The keys of the loop, the exchanger and the search are described in :doc:`/results/result-keys`.

Example
-------

.. code-block:: python

    from tmhp import GroundSourceHeatPump

    model = GroundSourceHeatPump(
        hp_capacity=8000,
        N_1=2, N_2=2, H_b=100,             # four boreholes of 100 m
        source_fluid="water",
        ground_flow_ref_lpm=80,            # rated flow of the whole loop
        ground_flow_control="optimal_power",
        variable_Rb=True, variable_ground_hx_UA=True,
    )
    row = model.analyze_steady(Q_r_iu=-5000, T0=7, T_a_room=20, T_bhe_wall=16)
    print(row["ground_flow_ratio"])        # 0.53 of the rated flow
    print(row["cop_sys [-]"])              # 6.56

.. _physical-hx-sizing-and-compressor-efficiencies:
.. _control-and-boundaries:
.. _module-boundaries-and-assumptions:

How it works
------------

.. dropdown:: How the ground exchanger is sized
   :name: ground-exchanger-size

   GSHP sizes each exchanger from its rating-point LMTD, the mean temperature difference that
   carries the nameplate duty: its conductance is ``UA = hp_capacity / LMTD``
   (:doc:`/validation/defaults`, *Heat-exchanger conductance*). At the rated loop flow the ground
   exchanger has one value as a condenser (``LMTD_ground_cond_rated``, cooling, 5.0 K) and one as
   an evaporator (``LMTD_ground_evap_rated``, heating, 6.5 K), 1600 and 1231 W/K for an 8 kW
   unit. A value given for one role alone serves both. The indoor coil has its own
   ``LMTD_iu_rated``, 7.5 K at the rated indoor airflow, 1067 W/K at 8 kW. The other defaults that
   follow the capacity are on the :ref:`GSHP page <gshp-defaults>`.

   The deprecated ``ground_hx_ua_per_capacity``, ``None`` by default, sizes both roles in
   proportion to the capacity, ``UA = ground_hx_ua_per_capacity * hp_capacity``, which is an LMTD of
   one over the coefficient (0.18 K^-1 gives 1440 W/K at 8 kW). ``LMTD_ground_cond_rated`` beside it
   is refused (``ValueError``); ``LMTD_ground_evap_rated`` beside it sets the evaporating role.

   The proportional coefficient is an engineering rule, not an empirical correlation. With
   3 L/min of water per kW, 1.2 times the rated capacity as exchanger duty and a 4 K leaving approach,
   ``UA = Cw * ln(1 + Qhx / (Cw * approach))`` is about 0.186 times the
   rated capacity; a coefficient near 0.18 therefore needs calibration for the
   equipment. Longo (2009, DOI 10.1016/j.expthermflusci.2008.09.004) supports only the
   qualitative dependence of condensation in plate exchangers on the mass flux.

.. dropdown:: How the flow is searched
   :name: ground-flow-search

   The search compares the objective over a coarse grid of flows, the limits, and the rated flow if
   it lies between them, and then refines the best one. At each flow the GSHP solver also minimises the
   power over the indoor approach. The ground approach is found so that the
   exchanger carries the duty of the cycle within 0.01 W or a relative 1e-5, and the source temperature
   closes within 1e-5 K. It lies between 1 and 20 K in cooling. In heating the lower end is the
   smallest approach the superheat admits, 5.5 K by default, and there the exchanger may have area to
   spare (:ref:`fixed-superheat`). An operating point the cycle cannot run is never used to bracket a
   solution.
   The result is checked against sweeps of the flow. It is not a proof of a global minimum where the
   feasible flows form separate ranges.

   In a run over time each flow is tried with the ground response over the whole step, its own load
   included, and only the chosen one enters the load history. A ground coupler of your own needs the
   method ``preview_wall_temperature_rise(n, time_arr, q_unit)`` for this.

   ``E_cmp_plus_pmp [W]`` is a diagnostic and not the objective of GSHP.
   ``flow_optimizer_success`` is false with zero evaluations when no search was run, at constant or
   prescribed flow.

.. dropdown:: Module boundaries and assumptions
   :name: ground-flow-modules

   * **Ground to wall** (:mod:`tmhp.g_function`, :mod:`tmhp.ground_coupling`). Loads are in W per metre
     of total borehole length, ``N_1 * N_2 * H_b``; extraction is positive and heat rejection negative.
     A step reports the rise of the wall temperature averaged over ``[t_n, t_n + dt]``, its own load
     included. An external coupler returns the same quantity and receives the step length when its
     ``reset`` accepts a ``dt_s`` keyword. Times past the computed horizon recompute the g-function.
   * **Wall to fluid** (:mod:`tmhp.borehole`). The resistance is that of :doc:`ground-response`.
     ``variable_Rb`` computes it at 101 flows and at the rated and the constant flow, and interpolates
     without extrapolation. It cannot be combined with an ``R_b`` of your own.
   * **Pump** (:mod:`tmhp.pump`). Darcy–Weisbach with laminar or Haaland friction. The boreholes are in
     parallel: each takes its share of the total flow through a pipe of length ``2 * H_b``, and their
     losses are not added. Constant pump efficiency is assumed; pump
     electrical input heats the loop liquid, as in the default model. ``pipe_inner_diameter`` is
     ``2 * r_in``, and another value is refused. ``dp_common`` is a deprecated name of ``dp_aux_ref``.
     A direct call of the pump functions with an auxiliary loss needs ``volume_flow_ref`` [m³/s].
   * **Exchanger** (:mod:`tmhp.heat_exchanger`). The refrigerant side has one temperature, so the
     effectiveness is ``1 - exp(-UA / (m cp))``. UA combines a water-side, a refrigerant-side and a
     constant resistance (0.5, 0.3 and 0.2 of the rated one) with flow exponents of 0.8. More flow can
     raise the conductance and lower the effectiveness. The rated refrigerant flow ``m_dot_ref_rated``
     comes from the compressor's reference state (:doc:`compressor`) unless you give a documented one.
   * **Compressor.** The maps every family uses (:doc:`compressor`). The objective counts the
     electrical input ``E_cmp [W]``; the shell heat loss stays outside the refrigerant cycle.

   The loop liquid is the model's ``source_fluid``: its properties enter the
   source-side heat balance and the computed borehole resistance, while the pump
   pressure loss and the loop-temperature closure of the coupled mode use the
   properties of water. ``variable_Rb`` uses both: it converts the loop flow to a
   mass flow with the density of water and uses the heat capacity of water, and
   it computes the convection inside the pipe with the density, viscosity and
   thermal conductivity of the loop liquid. A liquid other than water given with
   ``variable_Rb`` issues a ``UserWarning``.

   ``variable_ground_flow=True`` is a short form of ``ground_flow_control="optimal_power"``.
   For resistance units and flow conventions, see the
   `pygfunction pipe documentation <https://pygfunction.readthedocs.io/en/stable/modules/pipes.html>`_.

   ``UA_cond`` and ``UA_evap`` are deprecated inputs that keep their role in the cycle. An LMTD given
   beside them is refused (``ValueError``). A deprecated ``UA_ground_rated`` or ``UA_iu_rated`` given
   beside them takes precedence for its exchanger; ``ground_hx_ua_per_capacity``, and
   ``UA_ground_evap_rated`` without ``UA_ground_rated``, then have no effect on the cycle.

.. _loop-flow-inputs:
.. _reference-flow-is-independent-of-limits:
.. _rated-flow-is-independent-of-limits:

Flow inputs
-----------

Four inputs give the flow of the whole loop in L/min. Each has one role, and a change of one leaves
the others as they are.

.. list-table::
    :header-rows: 1
    :widths: 30 48 22

    * - Input
      - Role
      - By default
    * - ``ground_flow_ref_lpm``
      - The rated flow. The rated conductance of the exchanger, the rated borehole resistance and
        ``dp_aux_ref`` hold at it.
      - follows the capacity
    * - ``ground_flow_constant_lpm``
      - The flow of the constant control.
      - the rated flow
    * - ``ground_flow_min_lpm``, ``ground_flow_max_lpm``
      - The limits of the search. The constant flow, and a flow given in a call, have to lie between
        them; another value raises ``ValueError``.
      - 0.2 and 1.2 times the rated flow

The rated flow is ``0.75 × hp_capacity / (ρc × 3 K)`` for both families, with ``ρc`` the volumetric
heat capacity of the loop liquid. With the default loop liquid, 25 % ethylene glycol
(``source_fluid="MEG-25%"``), that is 15.4 L/min for the default 4 kW GSHP and 30.8 L/min for the
default 8 kW GSHPB (14.3 and 28.7 L/min with water); see :ref:`GSHP capacity defaults <gshp-defaults>`.

A rated value is not a limit. In a study that keeps the rated and the constant flow at 24 L/min and
lets the model choose between 9.6 and 36 L/min, the conductance of the exchanger at 36 L/min is above
the rated one if it follows the flow: 624 against 547 W/K for the default GSHP with water.

.. dropdown:: Two controls at one flow
   :name: two-controls-at-one-flow

   ``ground_flow_control="optimal_power"`` always computes the pump power with the hydraulic pump
   model. With that model on for the constant control as well (``hydraulic_pump=True``), forcing
   ``"optimal_power"`` with ``ground_flow_lpm`` to the constant flow gives the operating point of
   ``ground_flow_control="constant"``: the same ground UA, effective borehole resistance, refrigerant
   flow, compressor pressures, and pump, compressor and total power.

.. dropdown:: Older names of the inputs
   :name: older-flow-inputs

   ``dV_b_f_lpm`` is a deprecated name of ``ground_flow_ref_lpm``. ``ground_flow_min_ratio`` and
   ``ground_flow_max_ratio`` gave the limits as a ratio to the rated flow, and the argument
   ``ground_flow_ratio`` of ``analyze_steady`` the flow of one call. All of them still work, with a
   ``DeprecationWarning``, and the inputs in L/min take precedence. ``model.dV_b_f_m3s`` is the rated
   flow in m³/s.

.. _auxiliary-pressure-drop-and-operating-limits:
.. _ashrae-pressure-budget-calibration:

Pressure loss of the loop
-------------------------

The pressure loss has two terms. One is the loss of the borehole pipes at the flow of one borehole.
The other is everything else in the loop (exchanger, header, valves, strainer), given as
``dp_aux_ref`` [Pa] at the rated flow of the whole loop. It is zero by default, and a value above zero
switches the hydraulic pump on. The results give both terms and the total:
``ground_pressure_drop_bhe [Pa]``, ``ground_pressure_drop_aux [Pa]`` and
``ground_pressure_drop_total [Pa]``. The height of the borehole does not count in a closed loop.

Where the losses of the exchanger and the header are not known,
``tmhp.pump.calc_aux_loss_from_ashrae_grade`` turns an ASHRAE pumping grade into ``dp_aux_ref``.

.. dropdown:: Equations and sources
   :name: ground-pressure-sources

   .. math::

      \Delta p_{total}(\dot V) = \Delta p_{BHE}(\dot V)
        + \Delta p_{aux,ref}(\dot V/\dot V_{ref})^{n_{\Delta p}}

      E_{pmp} = \Delta p_{total}\dot V / \eta_{pmp}

   The exponent is ``dp_aux_exponent``, 2 by default. ASHRAE 2024 Systems and Equipment Chapter 44,
   Hydronic System Curves, supports approximately quadratic system resistance. ASHRAE 2023
   Applications SI Chapter 35, Table 8, provides closed-loop GSHP pumping and head guidelines. They
   are modelling guidance, not measured losses of an installation.

.. dropdown:: From an ASHRAE pumping grade to the loss
   :name: ashrae-grade-to-loss

   The grades A to D end at 140, 210, 280 and 420 kPa for the whole loop; grade F has no upper
   boundary (Kavanaugh and Rafferty 2014, *Geothermal Heating and Cooling: Design of Ground-Source
   Heat Pump Systems*, ASHRAE, Table 6.2, p. 185). The function takes the grade, the total rated
   flow (``volume_flow_ref``), the borehole geometry and the fluid properties, and subtracts the
   straight-pipe loss of one borehole from the boundary. Pass its ``dp_aux_ref`` to the heat pump
   with the same ``ground_flow_ref_lpm`` and ``dp_aux_exponent=2``. ``K_aux`` is based on the total
   flow in the auxiliary pipe and ``K_aux_branch`` on the flow of one borehole. Both are equivalent
   resistances of the loop, not measured fitting coefficients.

   The source table assumes 3 L/min/kW and 70 % hydraulic efficiency. To apply its boundary at a flow
   of your own is a modelling assumption, not a certified pumping grade. The function changes neither
   the rated flow nor the conductance of the exchanger nor the performance map of the pump.
