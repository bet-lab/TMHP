Ground-loop flow
================

GSHP and GSHPB offer an opt-in ground-loop model. The default is constant
flow, prescribed pump power, fixed UA and fixed effective borehole resistance.
In **all** modes the signed field-total extraction of a multi-borehole field is
divided by the total active length, ``N_1 * N_2 * H_b``.

Example
-------

.. code-block:: python

    from tmhp import GroundSourceHeatPump

    model = GroundSourceHeatPump(
        ref="R410A", hp_capacity=8000, V_cmp_ref=1.2e-5,
        LMTD_ground_cond_rated=4.0, LMTD_iu_rated=4.0,
        N_1=2, N_2=2, H_b=100, B=6, Ts=16,
        ground_flow_ref_lpm=80, ground_flow_constant_lpm=80,
        ground_flow_min_lpm=16, ground_flow_max_lpm=96,
        ground_flow_control="optimal_power",
        hydraulic_pump=True, pump_efficiency=0.6,
        variable_Rb=True, variable_ground_hx_UA=True,
        m_dot_ref_rated=0.04,
    )
    row = model.analyze_steady(
        Q_r_iu=-4000, T0=7, T_a_room=20, T_bhe_wall=16,
    )
    if row["converged"]:
        print(row["ground_flow_ratio"], row["cop_sys [-]"])

These inputs describe an example 8 kW unit, not a calibrated manufacturer's product.
The default search bounds (0.2–1.2), UA resistance fractions (0.5/0.3/0.2) and
flow exponents (0.8/0.8) are explicit modelling assumptions, not equipment limits
or validated refrigerant correlations. Supply values appropriate to the case.

Physical HX sizing and compressor efficiencies
----------------------------------------------

GSHP sizes each physical exchanger from its rating-point LMTD, the mean
temperature difference that carries the nameplate duty, so its conductance is
``UA = hp_capacity / LMTD`` (:doc:`/validation/defaults`, *Heat-exchanger
conductance*). The ground exchanger, at the rated loop flow, has one value as a
condenser (``LMTD_ground_cond_rated``, cooling, 5.0 K) and one as an evaporator
(``LMTD_ground_evap_rated``, heating, 6.5 K) — 1600 and 1231 W/K for an 8 kW
unit. A value given for only one role serves both.
``ground_hx_ua_per_capacity`` is ``None`` by default, which keeps these LMTDs.
Giving a value (deprecated) selects a proportional rule instead,
``UA = ground_hx_ua_per_capacity * hp_capacity`` for both roles, an LMTD of
one over the coefficient (0.18 K^-1 gives 1440 W/K at 8 kW).
``LMTD_ground_cond_rated`` is refused beside it (ValueError);
``LMTD_ground_evap_rated`` is taken beside it and sets the evaporating role.
The indoor coil takes its own
``LMTD_iu_rated`` (7.5 K) at the rated indoor airflow, 1067 W/K at 8 kW. The physical UAs remain attached to the same
hardware in cooling and heating.
The deprecated ``UA_cond``/``UA_evap`` inputs keep their cycle-role mapping
only when explicitly supplied. An LMTD input given with them is refused
(ValueError). A deprecated ``UA_ground_rated`` or ``UA_iu_rated`` given with
them takes precedence for its exchanger; ``ground_hx_ua_per_capacity``, and
``UA_ground_evap_rated`` without ``UA_ground_rated``, have no effect on the
cycle beside them.

A proportional coefficient is a reduced-order engineering sizing assumption,
not an empirical correlation from Longo (2009). Approximately 3 L/min/kW water
flow, 1.2 times rated capacity as HX duty and a 4 K leaving approach give
``UA = Cw * ln(1 + Qhx / (Cw * approach))``, approximately 0.186 times
rated capacity; a coefficient near 0.18 therefore needs equipment-specific
calibration. Longo's DOI 10.1016/j.expthermflusci.2008.09.004 supports only
qualitative mass-flux dependence of plate-HX condensation, not the capacity
coefficient.

GSHP takes its compressor from the default maps, like every family
(:mod:`tmhp.compressor_efficiency`). The volumetric efficiency sets speed
through ``m_dot = eta_v * displacement * speed * suction_density``. The
electrical compressor input is ``E_cmp = m_dot (h_2s - h_1) / eta_ov``;
refrigerant heat balances use the gas's enthalpy rise ``E_cmp_ref``, and the
shell heat loss ``E_cmp_loss`` (``Q_cmp_loss``, ``f_loss`` times ``E_cmp``) is
outside the refrigerant cycle. System COP and the flow objective include the
electrical input.

Control and boundaries
----------------------

``ground_flow_control="constant"`` runs the loop at ``ground_flow_constant_lpm``
(by default ``ground_flow_ref_lpm``) of the loop liquid ``source_fluid``, 25 %
ethylene glycol by default. ``optimal_power``
compares total electrical power at the same requested load: compressor + pump
+ indoor fan for GSHP, and compressor + pump for GSHPB. It always uses
hydraulic pump power, even if ``hydraulic_pump`` is not set. The convenience
flag ``variable_ground_flow=True`` selects ``optimal_power``. Variable UA and
variable resistance are separate opt-ins. For a fair control comparison,
enable the same component physics in both the constant and the optimal case.

``analyze_steady(..., ground_flow_lpm=actual_lpm)`` evaluates a prescribed candidate
within the explicit actual-flow bounds and skips the flow optimizer. This supports
objective curves and independent optimum checks. GSHP's inner solver minimizes
compressor + pump + indoor-fan power over the indoor approach, subject to ground
HX duty equality. Its outer solver also compares ``E_tot [W]``, including the
indoor fan. ``E_cmp_plus_pmp [W]`` is a component diagnostic only.
System COP is delivered indoor heat/cooling duty divided by ``E_tot [W]``.
The room temperature supplied to ``analyze_steady`` is used by both the cycle
and the indoor HX and appears unchanged in the output. Omitting it uses the
constructor's ``T_a_room``; candidate evaluations do not overwrite this setting.

For GSHP, ``T_bhe_wall`` fixes the wall temperature for the steady snapshot,
and the fluid leaving the borefield is closed against it through Rb* and the
loop flow, in the coupled solver and in the standard fixed-flow solver alike.
When it is omitted, the coupled solver uses the model's current wall
temperature (initially ``Ts``), while the standard solver keeps the model's
current fluid outlet temperature ``T_bhe_f_out`` (initially ``Ts``) as a fixed
source-fluid boundary.
For GSHPB, ``T_source`` is the prescribed BHE outlet fluid temperature. Supply ``T_bhe_wall`` to close the borehole wall/fluid balance
and make flow-dependent Rb* affect the cycle. Without it, the fixed source-fluid
boundary is retained, and Rb* affects the inferred wall temperature only.

In dynamic simulations, each candidate uses the ground response averaged over
the current step, including the candidate's own load, without committing a
load pulse. Only the selected operating point updates
history. To use the coupled flow mode with an external GSHPB ground coupler,
give the coupler the optional
``preview_wall_temperature_rise(n, time_arr, q_unit)`` method; a coupler
without it works with the default model.

Module boundaries and assumptions
---------------------------------

* ``g_function`` and ``ground_coupling`` describe ground-to-wall response.
  Loads are extraction-positive W/m; cooling heat rejection is negative.
  A step reports the wall-temperature rise averaged over ``[t_n, t_n + dt]``
  (step-mean g-function, own load included); an external coupler should
  return the same quantity, and receives the run's step length when its
  ``reset`` accepts a ``dt_s`` keyword. The step is always the run's own
  ``dt_s``, never the constructor's. Times past the precomputed horizon recompute the
  g-function rather than extrapolate it.
* ``borehole`` describes wall-to-fluid resistance in m K/W. The local
  resistance ``R_b`` and the internal pipe-to-pipe resistance ``R_a`` come
  from the multipole method; the axial correction is Hellström's
  ``R_b η coth η`` (``uniform_temperature``, identical to pygfunction) or
  ``R_b + H² / (3 R_a (ṁ c_p)²)`` (``uniform_heat_flux``), with
  ``η = H / (ṁ c_p √(R_b R_a))``. ``variable_Rb``
  precomputes 101 flow-grid values, including rated flow, and uses PCHIP with
  no extrapolation. A fixed user ``R_b`` override cannot be combined with it.
* ``pump`` uses Darcy–Weisbach with laminar/Haaland friction. Identical U-tubes
  are in parallel: branch flow is total flow / borehole count; pipe length is
  2H. Branch pressure losses are not added in series. Auxiliary HX, header,
  valve, strainer and common-pipe loss is specified by ``dp_aux_ref`` [Pa] at
  ``ground_flow_ref_lpm`` and scales with flow ratio to ``dp_aux_exponent``
  (default 2.0). With ``dp_aux_ref`` zero, only the BHE loss counts.
  ``dp_common`` is a deprecated alias of ``dp_aux_ref``, with a migration warning;
  it is never an absolute operating-point constant. When you call the
  low-level pump functions with a nonzero auxiliary loss, give them
  ``volume_flow_ref`` [m³/s]. Constant pump efficiency is assumed; pump
  electrical input heats the loop liquid, as in the default model.
  ``pipe_inner_diameter`` defaults to ``2*r_in``, and a value you supply must
  equal that default.
* ``heat_exchanger`` uses a constant-temperature refrigerant-side approximation:
  effectiveness = 1 - exp(-UA/(m cp)). UA is the inverse sum of water-side,
  refrigerant-side and constant rated resistances. Variable UA needs
  ``m_dot_ref_rated``: give it from a documented rating, or leave it to the
  constructor, which solves it at the compressor reference state
  (:doc:`compressor`).
  More flow can increase conductance while reducing effectiveness.
* ``ground_loop`` owns field units and component settings. ``ground_flow_control``
  provides the ground-specific closure, root and flow search. System classes
  retain the cycle, load-side control and tank orchestration.

The loop liquid is the model's ``source_fluid``: its properties enter the
source-side heat balance and the computed borehole resistance, while the pump
pressure loss and the loop-temperature closure of the coupled mode use the
properties of water. ``variable_Rb`` uses both: it converts the loop flow to a
mass flow with the density of water and uses the heat capacity of water, and
it computes the convection inside the pipe with the density, viscosity and
thermal conductivity of the loop liquid. A liquid other than water given with
``variable_Rb`` issues a ``UserWarning``. The model has no detailed
heat-exchanger geometry or header network, and it is not validated against
field measurements. The public functions in ``enex_functions``,
``hx_fan``, ``g_function`` and ``heat_transfer`` are imports of the
corresponding implementations.

Feasibility and reporting
-------------------------

The coupled solver requires ground HX duty equality (absolute tolerance 0.01 W
or relative tolerance 1e-5), source temperature closure (1e-5 K), valid cycle
states, compressor speed/pressure limits and delivery of the requested load.
The ground approach is searched over the existing 1–20 K interval. Valid
neighbouring samples bracket a root; invalid cycle points are never treated
as valid residuals. Flow selection compares a coarse grid, the bounds, rated
flow if in range, and a bounded scalar refinement. This numerical search is
checked against explicit flow sweeps; it is not a proof of a global minimum
for arbitrary disconnected feasible domains.

Inspect ``converged``, ``hx_feasible`` and ``failure_reason``. The modes treat a
ground exchanger too small for the request differently.

* In the coupled mode, and with a prescribed ``ground_flow_lpm``, neither model
  reduces the duty. The row is off with ``ground_hx_capacity_insufficient``,
  distinct from the compressor's limits: zero delivered heat and operating
  power and NaN COP. The row keeps what the attempt found: ``hx_feasible`` is
  false, the selected flow ratio (``ground_flow_ratio``) is NaN, and the heat
  the exchanger offered and the heat the cycle required are kept in
  ``Q_HX_available [W]``, ``Q_ref_required [W]``, ``hx_capacity_margin [W]``
  and ``hx_capacity_ratio``.
* In the default mode both models search for a smaller duty the exchanger
  carries. Where the search finds one, the row runs at it, with
  ``failure_reason`` ``"none"``, ``capacity_clamped="max"`` and that duty in
  ``Q_max [W]``; the duty need not be the largest one that runs. GSHPB names
  the limit as ``capacity_binding="source_heat_exchanger"``; GSHP reports
  ``capacity_binding="cycle"``. Where the search finds none, the row is off
  with zero delivered heat and operating power and NaN COP: GSHP reports
  ``ground_hx_capacity_insufficient`` and GSHPB ``hx_not_converged``. Both
  then report ``hx_feasible`` true, the flow ratio zero, those heats zero and
  the capacity ratio NaN.

Results include ``ground_flow_ratio``, ``dV_bhe_f [m3/s]``,
``m_dot_borehole [kg/s]``, ``R_b_eff [mK/W]``, ``UA_ground [W/K]``,
``E_cmp_plus_pmp [W]``, ``flow_optimizer_success``, ``flow_optimizer_nfev``,
``flow_bound_active``, ``Q_HX_available [W]``, ``Q_ref_required [W]``,
``hx_capacity_margin [W]``, ``hx_capacity_ratio``, ``approach_solver_success``
and ``approach_at_bound``. ``flow_optimizer_success=False`` with zero evaluations
means optimization was not run in constant/prescribed-flow mode.

For resistance units and flow conventions, see the
`pygfunction pipe documentation <https://pygfunction.readthedocs.io/en/stable/modules/pipes.html>`_.

.. _reference-flow-is-independent-of-limits:

Rated flow is independent of limits
-----------------------------------

Four flow inputs have separate roles: ``ground_flow_ref_lpm`` (the rated loop
flow, a fixed normalization), ``ground_flow_constant_lpm`` (constant command)
and ``ground_flow_min_lpm`` / ``ground_flow_max_lpm`` (search limits).
Increasing the maximum never changes the water denominator, the rated UA or
the rated/setpoint Rb* anchors. UA and fan power may exceed their rated values. See :doc:`/results/operating-limits`
for the ground-loop and fan inputs, their limits and their defaults.


Auxiliary pressure drop and operating limits
--------------------------------------------

.. math::

   \Delta p_{total}(\dot V) = \Delta p_{BHE}(\dot V)
     + \Delta p_{aux,ref}(\dot V/\dot V_{ref})^{n_{\Delta p}}

   E_{pmp} = \Delta p_{total}\dot V / \eta_{pmp}

``dp_aux_ref=0.0`` and ``dp_aux_exponent=2.0`` are shared GSHP/GSHPB defaults.
A nonzero auxiliary loss activates hydraulic pump evaluation. The rated flow
is independent of the maximum; ratios above one are supported. BHE pressure
uses branch flow and auxiliary pressure uses field-total flow. Diagnostics
``ground_pressure_drop_bhe [Pa]``, ``ground_pressure_drop_aux [Pa]`` and
``ground_pressure_drop_total [Pa]`` expose each contribution;
``ground_pressure_drop [Pa]`` is an alias for the total.

Keep the constant-flow setpoint within the stated minimum and maximum, also in
direct controller calls. An invalid setpoint raises ``ValueError``;
it is not silently clamped. Valid constant control uses the same setpoint at
every active load, and zero flow/power is reserved for off or failed points.

Generic ASHRAE fan control holds the airflow within 15–100 % of the fixed
rated flow. Hardware limits may narrow this interval; explicit custom fan curves
permit independently declared ranges. The unchanged empirical power curve
has no added electrical floor. Below-minimum duty clamps the airflow but
remains thermally infeasible until the indoor approach closes the heat duty.
A failed point is excluded from plots and savings, rather than interpreted
as zero-power operation. See :doc:`/results/operating-limits`.

ASHRAE 2024 Systems and Equipment Chapter 44, Hydronic System Curves, supports
approximately quadratic system resistance. ASHRAE 2023 Applications SI
Chapter 35, Table 8, provides closed-loop GSHP pumping/head guidelines. These
are modeling guidance, not measured loss data for any specific installation.
Static borehole elevation head is not added to this closed-loop model.

ASHRAE pressure-budget calibration
----------------------------------

``tmhp.pump.calc_aux_loss_from_ashrae_grade`` derives equivalent auxiliary
resistance from grade A-D and an explicit total rated flow (``volume_flow_ref``), borehole
geometry and fluid properties. Its single source is Kavanaugh & Rafferty
(2014), ASHRAE, *Geothermal Heating and Cooling: Design of Ground-Source
Heat Pump Systems*, Table 6.2, p. 185. The finite upper boundaries are
140, 210, 280 and 420 kPa. Grade F has no finite upper boundary.

The helper subtracts one parallel branch's straight-pipe pressure loss
from the budget. Pass its ``dp_aux_ref`` to the heat pump with the same
``ground_flow_ref_lpm`` and ``dp_aux_exponent=2``. ``K_aux`` is based on
total flow in the auxiliary pipe; ``K_aux_branch`` uses branch flow.
These are equivalent loop resistances, not measured fitting coefficients.

The source table assumes 3 L/min/kW and 70% hydraulic efficiency. Applying
its pressure boundary at a caller-selected flow is an explicit modeling
assumption, not a pumping-grade certification. The helper does not change
the rated flow, heat-exchanger UA or the electrical pump performance map.
