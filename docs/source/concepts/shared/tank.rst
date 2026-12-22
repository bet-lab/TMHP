.. _tank-balance:

==============
Hot-water tank
==============

The three boilers heat the same domestic hot-water tank. A step of a run
balances the heat of the condenser and of any solar collector or lamp, the
hot water drawn, the mains water that replaces it and the loss through the
wall. The row reports the temperature the tank ends on, ``T_tank_w [°C]``,
and whether the draw got the heat it asked for.

By default the tank is one fully mixed volume. The balance is implicit: the
draw and the loss act at the temperature of the end of the step. When the
compressor runs inside a step, and at which tank temperature its cycle is
solved, is described in :ref:`time-step-and-thermostat`.

A tank in a cold room cools below the mains temperature; the model does not
hold it there. A step whose balance has no root is solved again by bracketing
over 0–200 °C. If there is no solution in that range either, the step is taken
explicitly with the whole heat rate (heat pump, draw, loss, subsystems) and
a ``tmhp._tank_solve.TankSolveWarning`` names it.

.. _tank-hot-water-request:

What a run reports about the hot water
======================================

Every step reports the hot-water service: ``Q_dhw_request [W]`` is the
scheduled draw at the set point ``T_mix_w_out`` counted from the mains
temperature, ``Q_dhw_unmet [W]`` the part not delivered because the water
left the mixing valve below the set point (the tank was colder than it) or
a level-varying tank cut the draw. ``analyze_dynamic`` warns once
(``tmhp.dhw.DHWUnmetWarning``) when a run leaves demand unmet; see
:ref:`hot-water-service` for the run totals.

A step on which the thermostat called but the compressor could not run (an
off row with a ``failure_reason``), or ran below the nameplate duty
(``capacity_clamped == "max"``), is not reported while the run goes on.
``analyze_dynamic`` ends with one ``tmhp.OperatingLimitWarning`` that counts
such steps by limit and says what they did to the tank, and the same totals
are in ``df.attrs["operating_limits"]``; ``analyze_steady`` warns once about a
point that does not run or runs reduced (:ref:`operating-limit-warning`).

.. _tank-level:

A tank whose level varies
=========================

By default the tank stays full: mains water replaces each litre drawn.
With ``tank_always_full=False`` the level varies instead. The draw lowers
it, and a make-up valve opens when the level reaches
``tank_level_lower_bound`` (0.5) and admits ``dV_tank_w_in_refill``
(1 L/s) until the level is back at ``tank_level_upper_bound`` (1.0). The
valve is followed inside each step, so a step can refill part of its
length. ``prevent_simultaneous_flow=True`` acts on a tank kept full
instead: a step that draws takes no make-up, and a step without a draw
refills at ``dV_tank_w_in_refill`` until the tank is full, so the level
varies; with ``tank_always_full=False`` it changes nothing. A draw that would replace the whole tank in less than 10 s
(``tmhp._validation.DHW_TANK_TURNOVER_MIN_S``: 15 L/s for the 151 L default
tank) is refused as a unit slip -- the schedule is in m³/s, and a value in
L/s or L/min lands far above it; the same check applies to GSHPB, WSHPB and
``step()``. Either way the step balances the water and its energy
together,

.. math::

   C_\mathrm{full}\,(L_1 T_1 - L_0 T_0) = \Delta t\,\bigl(Q + \rho c\,(\dot V_\mathrm{in} T_\mathrm{in} - \dot V_\mathrm{out} T_1) - UA\,(T_1 - T_\mathrm{sur})\bigr),
   \qquad L_1 = L_0 + (\dot V_\mathrm{in} - \dot V_\mathrm{out})\,\Delta t / V,

with the draw at the end-of-step temperature. The envelope loss
``UA_tank_wall`` does not depend on the level. The tank never drains
below ``TANK_LEVEL_MIN`` (0.1 % of its volume): a draw beyond what it
holds plus its make-up is cut, and the cut is reported as
``dV_mix_w_out_unmet [m3/s]``. A run of a level-varying tank starts with
``tank_level_init`` of at least ``TANK_LEVEL_MIN``.

The reported ``tank_level [-]``, ``dV_tank_w_out [m3/s]`` and
``dV_tank_w_in [m3/s]`` are the ones the step's energy balance was solved
with, and ``dV_mix_w_out [m3/s]`` is the mixed water delivered.

.. _gshpb-tank-backends:

A tank with layers
==================

The base GSHPB supports three values of ``tank_model``. Only ``"lumped"``
takes a subsystem: a model with an ``stc``, ``pv`` or ``uv`` argument, and
the solar and battery variants, refuse the multi-node tanks
(``NotImplementedError``). ``GSHPB_STC_tank``, for example, circulates
water through a collector and back into a single mixed tank. A multi-node tank
keeps its volume -- every litre drawn is replaced at once -- so it cannot
hold the draw and the make-up apart: ``prevent_simultaneous_flow=True`` with
``"stratified"`` or ``"hybrid"`` raises ``ValueError`` (use the lumped tank
for a level that falls during a draw):

.. list-table::
   :header-rows: 1
   :widths: 18 82

   * - ``tank_model``
     - Tank
   * - ``"lumped"`` (default)
     - One fully mixed node.
   * - ``"stratified"``
     - ``n_tank_nodes`` nodes (:class:`tmhp.stratified_tank.StratifiedTank`,
       sub-stepped to a Courant number of 1): smooth, numerically diffusive.
   * - ``"hybrid"``
     - The same nodes with a tracked thermocline
       (:class:`tmhp.hybrid_tank.HybridStratifiedTank`): a sharp front
       between drawn and stored water.

In the multi-node modes the condenser is a coil immersed in the tank:
``K_tank_hx`` spread evenly over the nodes, or all of it at
``condenser_node`` (0 = top). ``K_tank_hx`` is the conductance of the tank
heat exchanger at the circulation flow (1,141 W/K for the default machine);
it equals ``UA_tank_hx`` (1,999 W/K) only for a coil without circulating
water (``m_dot_w_rated=0``). Heat flows only into water colder than the
refrigerant:

- The coil exchanges while the compressor runs. Over a step node ``i``
  receives ``f·K_i·(T_end − T_i)⁺``, with ``K_i`` the node's share of
  ``K_tank_hx``, ``f`` the row's
  ``runtime_fraction``, ``T_i`` the node's end-of-step temperature and
  ``T_end`` the exchanger temperature at which the nodes receive the step's
  condenser heat ``Q_ref_tank``, solved by the tank step: the condensing
  temperature the run ends on. A node as hot as the refrigerant receives
  nothing and no node is heated past ``T_end``.
- The cycle condenses at the temperature that coil needs. With cold water
  at the bottom and hot water above the refrigerant temperature, only the
  cold nodes take heat and the cycle condenses near them, below what the
  mean tank temperature would give; in a mixed tank the two agree, and a
  one-node ``"stratified"`` tank reproduces ``"lumped"``.
- The cycle of a step is solved at the **mean** of the condensing
  temperatures its run passes through, as the lumped tank solves it at the
  mean tank temperature of the run: the power of a step is the power along
  that path, not the power at the temperature the run ends on. The mean is
  the thermostat's mean tank temperature of the run plus how far the coil's
  condensing level lies above the tank's mean, read from trial steps of the
  node model over the run. ``T_ref_cond_sat_l [°C]`` is that mean;
  ``T_ref_cond_sat_l_peak [°C]`` is the highest condensing temperature of
  the step (the level the run ends on when it warms its water), which is
  the one no heated water exceeds. A long step therefore pays for the
  condenser its run had: a coil over the whole tank, 55 to 65 °C without a
  draw, takes 0.403 kWh at 60 s steps and 0.402 kWh at 600 s, as the lumped
  tank does.
- The condensing temperature a step ends on is not taken above the
  condensing limit. A step whose heat would need more is held instead: the
  heat goes to the coil's nodes below the envelope stop and none is heated
  past it; if they cannot take all of it the row's ``runtime_fraction``,
  heat and power are what they took
  (``hp_stop_reason == "condensing_limit"``) and the thermostat call
  stands. It is the same run in the next step, not a new start.
- A coil that reaches its envelope stop while the mean the thermostat reads
  is at the upper set point (within 0.5 K) has satisfied the thermostat:
  the call ends and the tank cools to the lower bound before the next
  start, as in the lumped tank. The two coincide whenever the set point is
  the envelope's own -- a requested set point above the envelope stop is
  capped at it (R32: 65 to 58.0 °C) -- and the coil spans the tank.
- The water around the coil can reach the envelope stop (the tank
  temperature at which the nameplate duty condenses on ``T_cond_max``,
  :ref:`condensing-limit`) while the mean the thermostat reads is still below the set point.
  The in-step thermostat stops the compressor when the coil's condensing
  level reaches the limit: after the run time at the nameplate duty that
  trial steps of the node model give for it (not at a mean temperature: with
  a large draw the coil's water warms while the mean falls). While the call
  stands it then holds the coil's water there: it runs the share of the rest
  of the step that delivers the heat the water loses (to the draw, the nodes
  below, the wall), never more than the nameplate duty at any moment -- when
  a cold front reaches the coil inside a long step the hold lasts until it
  would take more, and the compressor then runs flat out while the coil's
  water cools. The row is a normal
  one (``failure_reason == "none"``, ``hp_stop_reason ==
  "condensing_limit"``), and the condensing temperature never needs to go
  above the limit. With a top coil, R290, over 6 h the heat delivered agrees
  from 60 s to 600 s steps (0.240 kWh), and so does the electricity (0.0888
  and 0.0887 kWh).

Results of a multi-node tank agree between 60 s and 600 s steps within
about 2 % of heat and 5 % of electricity, the lumped tank's own margin
(``tank_model="stratified"`` with a top coil, R290, mixed water drawn at
6 L/min for an hour: the tank gives 206 and 210 L of it and is refilled
with as much as it gives; 5.85 and 5.98 kWh of heat, 2.06 and 2.13 kWh of
electricity). What remains is the node model's time
resolution: the cold front of a draw smears faster in long steps
(``docs/tank_backends/tank_backends.md``). The trial steps that read the
coil's level draw what the step itself does (the mixing valve takes more
tank water as the top cools), and the top node ends a step at the envelope
stop at most.

The thermostat reads the volume-average temperature ``T_tank_w [°C]``, so
on/off timing and delivered heat follow the lumped tank; with a coil that
reaches the top, the top node can sit several kelvin above
``T_tank_w_upper_bound`` while staying below ``T_cond``. Its tank balance
draws the hot water from the top node, not at the mean: the two take the
same heat while both are above the mixing set point, and a tank a draw has
left cold under a hot top still gives the scheduled heat (the lumped
balance would give lukewarm water, and a mean that rises while the tank's
falls). Hot water leaves
from the top: the mixing valve, ``T_mix_w_out``, ``Q_tank_w_out`` and
``X_tank_w_out`` use ``T_tank_w_out [°C]``, the temperature of the water that
left during the step. The multi-node modes add ``T_tank_w_out``,
``T_tank_w_top``, ``T_tank_w_bottom`` and ``T_ref_cond_sat_l_peak`` to the
result, and ``Q_tank_loss``
is the wall loss of the node profile. Each run closes
``Σ Q_ref_tank·dt = C_tank·ΔT_tank_w + Σ ρc·dV_tank_w_out·(T_tank_w_out −
T_tank_w_in)·dt + Σ Q_tank_loss·dt``. The storage exergy ``Xst_tank`` is still
evaluated at the mean temperature.
