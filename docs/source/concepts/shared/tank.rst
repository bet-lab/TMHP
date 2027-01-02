.. index:: ! tank temperature, ! hot-water tank, ! tank stratification

.. _tank-balance:

==============
Hot-water tank
==============

The boilers heat a tank of domestic hot water. By default it is one fully mixed volume with one
temperature, ``T_tank_w [°C]``: the tank to start with, and the only one of ASHPB and WSHPB. A GSHPB can
resolve the layers of its tank instead (:ref:`gshpb-tank-backends`). Choose layers when the question is
how hot the water leaves the tank, or where in the tank the coil should sit. Whichever tank it is, the
thermostat reads the mean temperature.

.. drawing:: tank-models
   :name: tank-models-drawing
   :alt: Three tanks side by side. The lumped tank has one temperature, which the water leaves at and the thermostat reads. The stratified tank is divided into layers from hot at the top to cold at the bottom, with a coil over its whole height. The hybrid tank has the same layers and a sharp front between hot and cold water, with a coil in its lowest layer. In both the water leaves at the temperature of the top, and the thermostat reads the mean.

   The three values of ``tank_model``, with the results each reports. The coil of a layered tank spans
   all layers or sits in one of them (``condenser_node``); either tank takes either coil. In the mixed
   tank the place of the condenser makes no difference.

The balance of a step
=====================

A step balances the heat of the condenser and of any solar collector or lamp, the hot water drawn, the
mains water that replaces it and the loss through the wall. The balance is implicit: the draw and the
loss act at the temperature of the end of the step, which is the ``T_tank_w [°C]`` of the row.
:ref:`time-step-and-thermostat` says when the compressor runs inside the step and at which tank
temperature its cycle is solved.

A tank in a cold room cools below the mains temperature; the model does not hold it there.

.. dropdown:: If the balance has no solution

   A step whose balance has no root is solved again by bracketing over 0–200 °C. If there is no
   solution in that range either, the step is taken explicitly with the whole heat rate (heat pump,
   draw, loss, subsystems) and a ``tmhp._tank_solve.TankSolveWarning`` names it.

.. _tank-hot-water-request:

What a run reports about the hot water
======================================

``Q_dhw_request [W]`` is the heat the scheduled draw asks for: water at the set point ``T_mix_w_out``,
counted from the mains temperature. ``Q_dhw_unmet [W]`` is the part not delivered, because the tank was
colder than the set point or a tank with a varying level ran short. ``analyze_dynamic`` warns once
when a run leaves demand unmet (``tmhp.dhw.DHWUnmetWarning``); :ref:`hot-water-service` gives the totals of
the run.

The steps on which the thermostat called and the compressor could not run, or ran below its nameplate
duty, are summed up in one ``tmhp.OperatingLimitWarning`` at the end of the run. It counts them by limit
and says what they did to the tank (:ref:`operating-limit-warning`).

.. _tank-level:

A tank whose level varies
=========================

The tank stays full by default: mains water replaces each litre drawn. With ``tank_always_full=False``
the draw lowers the level instead. A make-up valve opens when the level reaches
``tank_level_lower_bound`` (0.5) and admits ``dV_tank_w_in_refill`` (1 L/s) until it is back at
``tank_level_upper_bound`` (1.0). A step can refill for part of its length. The step balances the water
and its energy together, with the draw at the end-of-step temperature:

.. math::

   L_1 = L_0 + (\dot V_\mathrm{in} - \dot V_\mathrm{out})\,\Delta t / V

.. math::

   \begin{aligned}
   & C_\mathrm{full}\,(L_1 T_1 - L_0 T_0) / \Delta t \\
   & \quad = Q + \rho c\,(\dot V_\mathrm{in} T_\mathrm{in} - \dot V_\mathrm{out} T_1) \\
   & \qquad {} - UA\,(T_1 - T_\mathrm{sur})
   \end{aligned}

Here ``L`` is the level and ``T`` the tank temperature, at the start (0) and the end (1) of the step;
``V`` is the volume of the tank and ``C_full`` its heat capacity when full, ``Q`` the heat of the condenser
and any collector, and ``T_sur`` the temperature of the room.

``tank_level [-]``, ``dV_tank_w_out [m3/s]`` and ``dV_tank_w_in [m3/s]`` are the values that balance used,
and ``dV_mix_w_out [m3/s]`` is the mixed water delivered. The loss ``UA_tank_wall`` does not depend on
the level.

``prevent_simultaneous_flow=True`` acts on a tank kept full instead: a step that draws takes no make-up,
and a step without a draw refills at ``dV_tank_w_in_refill`` until the tank is full, so the level varies;
with ``tank_always_full=False`` it changes nothing.

.. dropdown:: The lowest level, and a draw too large for the tank

   The tank never drains below ``TANK_LEVEL_MIN`` (0.1 % of its volume): a draw beyond what it
   holds plus its make-up is cut, and the cut is reported as ``dV_mix_w_out_unmet [m3/s]``. A run
   of a level-varying tank starts with ``tank_level_init`` of at least ``TANK_LEVEL_MIN``.

   A draw that would replace the whole tank in less than 10 s
   (``tmhp._validation.DHW_TANK_TURNOVER_MIN_S``: 15 L/s for the 151 L default tank) is refused as
   a unit slip -- the schedule is in m³/s, and a value in L/s or L/min lands far above it; the same
   check applies to GSHPB, WSHPB and ``step()``.

.. _gshpb-tank-backends:

A tank with layers
==================

``GroundSourceHeatPumpBoiler`` takes ``tank_model``:

- ``"lumped"``, the default, is the mixed tank.
- ``"stratified"`` divides it into ``n_tank_nodes`` layers (10), the nodes of the model, each with its own
  temperature (:class:`tmhp.stratified_tank.StratifiedTank`). The boundary between hot and cold water
  widens as it moves, the more so the fewer the layers.
- ``"hybrid"`` has the same layers and follows that boundary itself
  (:class:`tmhp.hybrid_tank.HybridStratifiedTank`): it stays a sharp front between the water drawn in and
  the water stored.

The condenser is a coil in the tank. Its conductance ``K_tank_hx`` is spread evenly over the layers, or
all of it is in one, ``condenser_node`` (0 is the top). Three things then differ from the mixed tank:

- **The cycle condenses near the water it heats.** Heat flows only into water colder than the
  refrigerant. With cold water at the bottom and hot water above it, only the cold layers take heat, and
  the cycle condenses near them, below what the mean temperature would give. In a mixed tank the two
  agree.
- **The compressor can stop before the mean reaches the set point.** The water around the coil has its
  own cut-out (:ref:`condensing-limit`), and the compressor holds it there, with
  ``hp_stop_reason == "condensing_limit"``.
- **The water leaves hotter than the mean.** ``T_tank_w_out [°C]`` is the temperature of the water that
  left the top during the step. The top layer can be several kelvin above ``T_tank_w_upper_bound``. After a
  large draw a hot top still gives the scheduled heat, where the mixed tank would give lukewarm water.

A layered tank takes no collector, PV array or UV lamp (``NotImplementedError``), stays full
(``prevent_simultaneous_flow=True`` raises ``ValueError``) and refuses
``condensing_limit_control="reduce_duty"``: a charge ends at the cut-out, where the mixed tank by
default charges on at a reduced duty (:doc:`/concepts/shared/condensing-limit-charging`).

.. dropdown:: The heat each layer takes, and the temperature the cycle condenses at

   ``K_tank_hx`` is the conductance of the tank heat exchanger at the circulation flow (1,142 W/K
   for the default machine); it equals ``UA_tank_hx`` (2,000 W/K) only for a coil without
   circulating water (``m_dot_w_rated=0``).

   The coil exchanges while the compressor runs. Over a step node ``i`` receives ``f·K_i·(T_end −
   T_i)⁺``, with ``K_i`` the node's share of ``K_tank_hx``, ``f`` the row's ``runtime_fraction``,
   ``T_i`` the node's end-of-step temperature and ``T_end`` the exchanger temperature at which the
   nodes receive the step's condenser heat ``Q_ref_tank``, solved by the tank step: the condensing
   temperature the run ends on.

   A node as hot as the refrigerant receives nothing and no node is heated past ``T_end``.

   A one-node ``"stratified"`` tank reproduces ``"lumped"``.

   The cycle of a step is solved at the **mean** of the condensing temperatures its run passes
   through, as the lumped tank solves it at the mean tank temperature of the run: the power of a
   step is the power along that path, not the power at the temperature the run ends on.

   The mean is the thermostat's mean tank temperature of the run plus how far the coil's condensing
   level lies above the tank's mean, read from trial steps of the node model over the run.

   ``T_ref_cond_sat_l [°C]`` is that mean; ``T_ref_cond_sat_l_peak [°C]`` is the highest condensing
   temperature of the step (the level the run ends on when it warms its water), which is the one no
   heated water exceeds.

   A long step therefore pays for the condenser its run had: a coil over the whole tank, 55 to 65
   °C without a draw, takes 0.414 kWh at 60 s steps and 0.413 kWh at 600 s, as the lumped tank
   does.

.. dropdown:: The cut-out at the coil

   The *envelope stop* is the tank temperature at which the nameplate duty condenses on
   ``T_cond_max`` (:ref:`condensing-limit`).

   The water around the coil can reach the envelope stop while the mean the thermostat reads is
   still below the set point. The in-step thermostat stops the compressor when the coil's
   condensing level reaches the limit: after the run time at the nameplate duty that trial steps of
   the node model give for it (not at a mean temperature: with a large draw the coil's water warms
   while the mean falls).

   While the call stands it then holds the coil's water there: it runs the share of the rest of the
   step that delivers the heat the water loses (to the draw, the nodes below, the wall), never more
   than the nameplate duty at any moment -- when a cold front reaches the coil inside a long step
   the hold lasts until it would take more, and the compressor then runs flat out while the coil's
   water cools.

   The row is a normal one (``failure_reason == "none"``, ``hp_stop_reason ==
   "condensing_limit"``), and the condensing temperature never needs to go above the limit.

   With a top coil, R290, over 6 h the heat delivered agrees from 60 s to 600 s steps (0.240 kWh),
   and so does the electricity (0.0914 and 0.0913 kWh).

   The condensing temperature a step ends on is not taken above the condensing limit. A step whose
   heat would need more is held instead: the heat goes to the coil's nodes below the envelope stop
   and none is heated past it; if they cannot take all of it the row's ``runtime_fraction``, heat
   and power are what they took (``hp_stop_reason == "condensing_limit"``) and the thermostat call
   stands. It is the same run in the next step, not a new start.

   A coil that reaches its envelope stop while the mean the thermostat reads is at the upper set
   point (within 0.5 K) has satisfied the thermostat: the call ends and the tank cools to the lower
   bound before the next start, as in the lumped tank.

   The two coincide whenever the set point is the envelope's own -- a requested set point above the
   envelope stop is capped at it (R32: 65 to 58.0 °C) -- and the coil spans the tank.

.. dropdown:: Step length

   Results of a multi-node tank agree between 60 s and 600 s steps within about 2 % of heat and 5 %
   of electricity, the lumped tank's own margin (``tank_model="stratified"`` with a top coil, R290,
   mixed water drawn at 6 L/min for an hour: the tank gives 206 and 210 L of it and is refilled
   with as much as it gives; 5.85 and 5.98 kWh of heat, 2.10 and 2.18 kWh of electricity).

   What remains is the node model's time resolution: the cold front of a draw smears faster in long
   steps (``docs/tank_backends/tank_backends.md``). The trial steps that read the coil's level draw
   what the step itself does (the mixing valve takes more tank water as the top cools), and the top
   node ends a step at the envelope stop at most.

.. dropdown:: The heat a run accounts for

   The thermostat reads the volume-average temperature ``T_tank_w [°C]``, so on/off timing and
   delivered heat follow the lumped tank; with a coil that reaches the top, the top node can sit
   several kelvin above ``T_tank_w_upper_bound`` while staying below ``T_cond``.

   The tank balance draws the hot water from the top node, not at the mean: the two take the same
   heat while both are above the mixing set point, and a tank a draw has left cold under a hot top
   still gives the scheduled heat (the lumped balance would give lukewarm water, and a mean that
   rises while the tank's falls).

   Hot water leaves from the top: the mixing valve, ``T_mix_w_out``, ``Q_tank_w_out`` and
   ``X_tank_w_out`` use ``T_tank_w_out [°C]``, the temperature of the water that left during the
   step. The multi-node modes add ``T_tank_w_out``, ``T_tank_w_top``, ``T_tank_w_bottom``,
   ``T_ref_cond_sat_l_peak`` and the geometric mean temperatures ``T_tank_w_geomean`` and
   ``T_tank_w_geomean_start`` to the result, and ``Q_tank_loss`` is the wall loss of the node
   profile.

   Each run closes ``Σ Q_ref_tank·dt = C_tank·ΔT_tank_w + Σ ρc·dV_tank_w_out·(T_tank_w_out −
   T_tank_w_in)·dt + Σ Q_tank_loss·dt``.

   The exergy stored in the tank is that of all the nodes: ``B = Σ C_i·[(T_i − T0) −
   T0·ln(T_i / T0)] = C_tank·[(T̄ − T0) − T0·ln(T_g / T0)]`` [J] with their arithmetic mean ``T̄``
   (``T_tank_w``) and geometric mean ``T_g`` (``T_tank_w_geomean``) by volume. ``Xst_tank [W]`` is
   its change over the step, ``(B_end − B_start) / dt``.
